package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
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
	original := tailwindBinary
	t.Cleanup(func() { tailwindBinary = original })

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
