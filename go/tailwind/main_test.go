package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/lxzan/gws"
)

type fakeSubscriber struct {
	mu       sync.Mutex
	messages [][]byte
	closed   bool
}

func (f *fakeSubscriber) SetDeadline(time.Time) error {
	return nil
}

func (f *fakeSubscriber) WriteMessage(_ gws.Opcode, payload []byte) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	copied := make([]byte, len(payload))
	copy(copied, payload)
	f.messages = append(f.messages, copied)
	return nil
}

func (f *fakeSubscriber) WriteClose(_ uint16, _ []byte) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.closed = true
	return nil
}

func (f *fakeSubscriber) responses() []serverResponse {
	f.mu.Lock()
	defer f.mu.Unlock()
	out := make([]serverResponse, 0, len(f.messages))
	for _, message := range f.messages {
		var response serverResponse
		if err := json.Unmarshal(message, &response); err != nil {
			continue
		}
		out = append(out, response)
	}
	return out
}

func TestRoomBroadcastsToAllSubscribers(t *testing.T) {
	room := newRoom("room")
	first := &fakeSubscriber{}
	second := &fakeSubscriber{}
	if err := room.join("first", first); err != nil {
		t.Fatal(err)
	}
	if err := room.join("second", second); err != nil {
		t.Fatal(err)
	}
	if _, ok := room.beginCompile(); !ok {
		t.Fatal("expected compile to start")
	}

	room.appendAndBroadcast("chunk-one")

	for name, subscriber := range map[string]*fakeSubscriber{
		"first":  first,
		"second": second,
	} {
		responses := subscriber.responses()
		if len(responses) != 1 {
			t.Fatalf("%s received %d messages, want 1", name, len(responses))
		}
		if responses[0].Type != responseChunk || responses[0].Css != "chunk-one" {
			t.Fatalf("%s received %#v", name, responses[0])
		}
	}
	room.finishCompile()
}

func TestLateSubscriberReceivesSnapshotThenNewChunks(t *testing.T) {
	room := newRoom("room")
	first := &fakeSubscriber{}
	if err := room.join("first", first); err != nil {
		t.Fatal(err)
	}
	if _, ok := room.beginCompile(); !ok {
		t.Fatal("expected compile to start")
	}
	room.appendAndBroadcast("one")

	late := &fakeSubscriber{}
	if err := room.join("late", late); err != nil {
		t.Fatal(err)
	}
	snapshot := late.responses()
	if len(snapshot) != 1 || snapshot[0].Css != "one" {
		t.Fatalf("late subscriber snapshot = %#v, want one chunk", snapshot)
	}

	room.appendAndBroadcast("two")
	lateResponses := late.responses()
	if len(lateResponses) != 2 || lateResponses[1].Css != "two" {
		t.Fatalf("late subscriber responses = %#v", lateResponses)
	}
	room.finishCompile()
}

func TestBeginCompileIsSingleFlightPerRoom(t *testing.T) {
	room := newRoom("room")
	subscriber := &fakeSubscriber{}
	if err := room.join("subscriber", subscriber); err != nil {
		t.Fatal(err)
	}
	if _, ok := room.beginCompile(); !ok {
		t.Fatal("first compile should start")
	}
	if _, ok := room.beginCompile(); ok {
		t.Fatal("second compile should not start")
	}
	room.finishCompile()
}

func TestLeavingLastSubscriberCancelsCompile(t *testing.T) {
	room := newRoom("room")
	subscriber := &fakeSubscriber{}
	if err := room.join("subscriber", subscriber); err != nil {
		t.Fatal(err)
	}
	ctx, ok := room.beginCompile()
	if !ok {
		t.Fatal("expected compile to start")
	}

	done := make(chan struct{})
	go func() {
		<-ctx.Done()
		close(done)
	}()

	if !room.leave("subscriber", subscriber) {
		t.Fatal("expected room to become empty")
	}

	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("compile context was not cancelled")
	}
}

func TestAppendAfterFinishIsIgnored(t *testing.T) {
	room := newRoom("room")
	subscriber := &fakeSubscriber{}
	if err := room.join("subscriber", subscriber); err != nil {
		t.Fatal(err)
	}
	if _, ok := room.beginCompile(); !ok {
		t.Fatal("expected compile to start")
	}
	room.finishCompile()
	room.appendAndBroadcast("late")
	if got := len(subscriber.responses()); got != 0 {
		t.Fatalf("received %d messages after finish, want 0", got)
	}
}

func TestCompileEndpointRejectsUnauthorizedRequest(t *testing.T) {
	application := &hub{slots: make(chan struct{}, 1), token: "secret"}
	request := httptest.NewRequest(
		http.MethodPost,
		"/compile",
		strings.NewReader(`{"stylesheet":"@import 'tailwindcss';"}`),
	)
	recorder := httptest.NewRecorder()

	application.handleCompile(recorder, request)

	if recorder.Code != http.StatusUnauthorized {
		t.Fatalf("status = %d, want %d", recorder.Code, http.StatusUnauthorized)
	}
}

func TestCompileEndpointReturnsBoundedBusyError(t *testing.T) {
	application := &hub{slots: make(chan struct{}, 1)}
	application.slots <- struct{}{}
	request := httptest.NewRequest(
		http.MethodPost,
		"/compile",
		strings.NewReader(`{"stylesheet":"@import 'tailwindcss';"}`),
	)
	recorder := httptest.NewRecorder()

	application.handleCompile(recorder, request)

	if recorder.Code != http.StatusTooManyRequests {
		t.Fatalf("status = %d, want %d", recorder.Code, http.StatusTooManyRequests)
	}
	if !strings.Contains(recorder.Body.String(), errCompilerBusy.Error()) {
		t.Fatalf("body = %q, want busy error", recorder.Body.String())
	}
}

func TestHealthzReflectsBinaryAvailability(t *testing.T) {
	originalBinary := tailwindBinary
	originalPluginDir := daisyUIPluginDir
	t.Cleanup(func() {
		tailwindBinary = originalBinary
		daisyUIPluginDir = originalPluginDir
	})

	daisyUIPluginDir = t.TempDir()
	pluginPath := filepath.Join(daisyUIPluginDir, daisyUIPluginFile)
	if err := os.WriteFile(pluginPath, []byte("plugin"), 0o644); err != nil {
		t.Fatal(err)
	}

	tailwindBinary = "sh"
	recorder := httptest.NewRecorder()
	(&hub{}).handleHealthz(recorder, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	if recorder.Code != http.StatusOK {
		t.Fatalf("status = %d, want %d", recorder.Code, http.StatusOK)
	}

	tailwindBinary = "definitely-not-a-tailwind-binary"
	recorder = httptest.NewRecorder()
	(&hub{}).handleHealthz(recorder, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	if recorder.Code != http.StatusServiceUnavailable {
		t.Fatalf("status = %d, want %d", recorder.Code, http.StatusServiceUnavailable)
	}
}

func TestHealthzRequiresDaisyUIPlugin(t *testing.T) {
	originalBinary := tailwindBinary
	originalPluginDir := daisyUIPluginDir
	t.Cleanup(func() {
		tailwindBinary = originalBinary
		daisyUIPluginDir = originalPluginDir
	})

	tailwindBinary = "sh"
	daisyUIPluginDir = t.TempDir()

	recorder := httptest.NewRecorder()
	(&hub{}).handleHealthz(recorder, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	if recorder.Code != http.StatusServiceUnavailable {
		t.Fatalf("status = %d, want %d", recorder.Code, http.StatusServiceUnavailable)
	}

	if err := os.WriteFile(filepath.Join(daisyUIPluginDir, daisyUIPluginFile), []byte("plugin"), 0o644); err != nil {
		t.Fatal(err)
	}
	recorder = httptest.NewRecorder()
	(&hub{}).handleHealthz(recorder, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	if recorder.Code != http.StatusOK {
		t.Fatalf("status = %d, want %d", recorder.Code, http.StatusOK)
	}
}

func TestPrepareStylesheetRewritesBarePlugin(t *testing.T) {
	pluginDir := t.TempDir()
	writePluginFiles(t, pluginDir)
	withPluginDir(t, pluginDir)

	dir := t.TempDir()
	stylesheet := `@plugin "daisyui" { include: button; }`
	got, err := prepareStylesheet(dir, stylesheet)
	if err != nil {
		t.Fatal(err)
	}

	if !strings.Contains(got, `@plugin "./daisyui.mjs" { include: button; }`) {
		t.Fatalf("stylesheet = %q", got)
	}
	if !strings.Contains(got, `@source not "./daisyui{,*}.mjs";`) {
		t.Fatalf("stylesheet = %q", got)
	}
	for _, name := range []string{daisyUIPluginFile, daisyUIThemePluginFile} {
		if _, err := os.Stat(filepath.Join(dir, name)); err != nil {
			t.Fatalf("plugin %s was not copied: %v", name, err)
		}
	}
}

func TestPrepareStylesheetRewritesThemePlugin(t *testing.T) {
	pluginDir := t.TempDir()
	writePluginFiles(t, pluginDir)
	withPluginDir(t, pluginDir)

	dir := t.TempDir()
	stylesheet := `@plugin "daisyui" { include: button; }
@plugin "daisyui/theme" { name: "brand"; }`
	got, err := prepareStylesheet(dir, stylesheet)
	if err != nil {
		t.Fatal(err)
	}

	if !strings.Contains(got, `@plugin "./daisyui-theme.mjs" {`) {
		t.Fatalf("stylesheet = %q", got)
	}
	if strings.Contains(got, `@plugin "daisyui/theme"`) {
		t.Fatalf("stylesheet = %q", got)
	}
}

func TestPrepareStylesheetLeavesExplicitPath(t *testing.T) {
	dir := t.TempDir()
	stylesheet := `@plugin "./custom.mjs";`
	got, err := prepareStylesheet(dir, stylesheet)
	if err != nil {
		t.Fatal(err)
	}
	if got != stylesheet {
		t.Fatalf("stylesheet = %q", got)
	}
}

func TestPrepareStylesheetRequiresPluginFiles(t *testing.T) {
	withPluginDir(t, t.TempDir())

	_, err := prepareStylesheet(t.TempDir(), `@plugin "daisyui";`)
	if err == nil {
		t.Fatal("expected an error for missing plugin files")
	}
}

func writePluginFiles(t *testing.T, dir string) {
	t.Helper()
	for _, name := range []string{daisyUIPluginFile, daisyUIThemePluginFile} {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(name), 0o644); err != nil {
			t.Fatal(err)
		}
	}
}

func withPluginDir(t *testing.T, dir string) {
	t.Helper()
	original := daisyUIPluginDir
	daisyUIPluginDir = dir
	t.Cleanup(func() { daisyUIPluginDir = original })
}

func TestForEachUTF8ChunkKeepsRunesIntact(t *testing.T) {
	input := strings.Repeat("é", 10)
	var got strings.Builder

	err := forEachUTF8Chunk(strings.NewReader(input), 3, func(chunk string) error {
		got.WriteString(chunk)
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	if got.String() != input {
		t.Fatalf("got %q, want %q", got.String(), input)
	}
}

func TestWriteCompiledJSONStreamsFile(t *testing.T) {
	path := filepath.Join(t.TempDir(), "output.css")
	payload := strings.Repeat("body{color:red}", 10000)
	if err := os.WriteFile(path, []byte(payload), 0o644); err != nil {
		t.Fatal(err)
	}

	recorder := httptest.NewRecorder()
	if err := writeCompiledJSON(recorder, path, int64(len(payload)+1)); err != nil {
		t.Fatal(err)
	}

	var response struct {
		Stylesheet string `json:"stylesheet"`
	}
	if err := json.Unmarshal(recorder.Body.Bytes(), &response); err != nil {
		t.Fatal(err)
	}
	if response.Stylesheet != payload {
		t.Fatalf("got %d bytes, want %d", len(response.Stylesheet), len(payload))
	}
}

func TestValidateStylesheetLimits(t *testing.T) {
	if !validateStylesheetLimit("@import 'tailwindcss';\n", 1024) {
		t.Fatal("valid stylesheet was rejected")
	}
	if validateStylesheetLimit("", 1024) {
		t.Fatal("empty stylesheet was accepted")
	}
	if validateStylesheetLimit("@import 'tailwindcss';\n", 4) {
		t.Fatal("oversized stylesheet was accepted")
	}
}
