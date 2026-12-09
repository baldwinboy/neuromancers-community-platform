package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/lxzan/gws"
	"github.com/tdewolff/parse/css"
)

const (
	// Heartbeat handling.
	pingInterval         = 5 * time.Second
	heartbeatWaitTimeout = 10 * time.Second

	// Payload and output limits.
	maxStylesheetBytes = 1 << 20  // 1 MiB of raw CSS
	maxMessageBytes    = 2 << 20  // JSON envelope overhead allowance
	maxOutputBytes     = 16 << 20 // compiled CSS hard cap
	outputChunkSize    = 32 << 10 // stream chunks, split on UTF-8 boundaries

	// Compilation.
	compileTimeout            = 30 * time.Second
	defaultCompileConcurrency = 2
	maxCompileConcurrency     = 8

	// WebSocket close codes (RFC 6455).
	closeGoingAway       = 1001
	closePolicyViolation = 1008

	// Session storage keys.
	sessionKeyNonce     = "nonce"
	sessionKeyConnID    = "connectionID"
	defaultTailwindPath = "/usr/local/bin/tailwindcss"

	// daisyUI plugin bundles, copied into each compile workspace so the input
	// stylesheet can load them by a relative path.
	defaultDaisyUIPluginDir = "/opt/daisyui"
	daisyUIPluginFile       = "daisyui.mjs"
	daisyUIThemePluginFile  = "daisyui-theme.mjs"
)

var (
	noncePattern     = regexp.MustCompile(`^[A-Za-z0-9_-]{22,128}$`)
	tailwindBinary   = defaultTailwindPath
	daisyUIPluginDir = envOr("DAISYUI_PLUGIN_DIR", defaultDaisyUIPluginDir)
	errCompilerBusy  = errors.New("compiler busy")
)

func envOr(name, fallback string) string {
	if value := strings.TrimSpace(os.Getenv(name)); value != "" {
		return value
	}
	return fallback
}

type (
	clientMessageType string
	serverMessageType string
)

const (
	requestCompile clientMessageType = "compile"

	responseChunk serverMessageType = "chunk"
	responseError serverMessageType = "error"
	responseDone  serverMessageType = "done"
)

type clientBody struct {
	Type       clientMessageType `json:"type"`
	Stylesheet string            `json:"stylesheet"`
}

type serverResponse struct {
	Type    serverMessageType `json:"type"`
	Css     string            `json:"css,omitempty"`
	Message string            `json:"message,omitempty"`
}

type errorResponse struct {
	Error string `json:"error"`
}

// subscriber is the subset of *gws.Conn the room needs. Keeping it small makes
// room broadcast and late-join behaviour unit-testable without real sockets.
type subscriber interface {
	SetDeadline(time.Time) error
	WriteMessage(gws.Opcode, []byte) error
	WriteClose(uint16, []byte) error
}

type room struct {
	key string

	conns *gws.ConcurrentMap[string, subscriber]

	mu        sync.Mutex
	compiling bool
	chunks    []string
	cancel    context.CancelFunc
}

type hub struct {
	rooms *gws.ConcurrentMap[string, *room]
	slots chan struct{}
	token string

	mu sync.Mutex
}

func main() {
	if len(os.Args) > 1 && os.Args[1] == "-healthcheck" {
		if err := healthStatus(); err != nil {
			log.Print(err)
			os.Exit(1)
		}
		return
	}
	runServer()
}

// healthStatus reports whether the sidecar can compile CSS. It is shared by
// /healthz and the container healthcheck flag so both agree.
func healthStatus() error {
	if _, err := exec.LookPath(tailwindBinary); err != nil {
		return fmt.Errorf("tailwind binary unavailable: %w", err)
	}
	if _, err := os.Stat(filepath.Join(daisyUIPluginDir, daisyUIPluginFile)); err != nil {
		return fmt.Errorf("daisyUI plugin unavailable: %w", err)
	}
	return nil
}

func runServer() {
	if _, err := exec.LookPath(tailwindBinary); err != nil {
		log.Printf("TailwindCSS binary not found: %s", err)
	}

	application := newHub()

	upgrader := gws.NewUpgrader(application, &gws.ServerOption{
		CheckUtf8Enabled: true,
		Recovery:         gws.Recovery,
		PermessageDeflate: gws.PermessageDeflate{
			Enabled:               true,
			ServerContextTakeover: true,
			ClientContextTakeover: true,
		},
		ReadMaxPayloadSize: maxMessageBytes,
		Authorize:          application.handleAuth,
	})

	mux := newMux(application, upgrader)
	certFilePath, certFilePathSet := os.LookupEnv("GO_SERVER_CERT_FILE_PATH")
	keyFilePath, keyFilePathSet := os.LookupEnv("GO_SERVER_KEY_FILE_PATH")
	serverPort := os.Getenv("ADDR")

	srv := &http.Server{
		Addr:              serverPort,
		Handler:           mux,
		ReadHeaderTimeout: heartbeatWaitTimeout,
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	serveErr := make(chan error, 1)
	go func() {
		var err error
		if certFilePathSet && keyFilePathSet {
			err = srv.ListenAndServeTLS(certFilePath, keyFilePath)
		} else {
			err = srv.ListenAndServe()
		}
		if err != nil && !errors.Is(err, http.ErrServerClosed) {
			serveErr <- err
		}
	}()

	select {
	case _ = <-serveErr:
		return
	case <-ctx.Done():
	}

	shutdownCtx, cancel := context.WithTimeout(context.Background(), heartbeatWaitTimeout)
	defer cancel()
	_ = srv.Shutdown(shutdownCtx)

	application.closeAll()
}

func newMux(application *hub, upgrader *gws.Upgrader) *http.ServeMux {
	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		socket, err := upgrader.Upgrade(w, r)
		if err != nil {
			return
		}
		go func() {
			socket.ReadLoop()
		}()
	})
	mux.HandleFunc("/compile", application.handleCompile)
	mux.HandleFunc("/healthz", application.handleHealthz)
	return mux
}

func newHub() *hub {
	concurrency := defaultCompileConcurrency
	if raw := strings.TrimSpace(os.Getenv("COMPILE_CONCURRENCY")); raw != "" {
		if value, err := strconv.Atoi(raw); err == nil && value > 0 {
			concurrency = value
		}
	}
	if concurrency > maxCompileConcurrency {
		concurrency = maxCompileConcurrency
	}

	return &hub{
		rooms: gws.NewConcurrentMap[string, *room](),
		slots: make(chan struct{}, concurrency),
		token: strings.TrimSpace(os.Getenv("TAILWIND_CSS_API_TOKEN")),
	}
}

func (h *hub) OnOpen(socket *gws.Conn) {
	nonce, ok := loadSession[string](socket.Session(), sessionKeyNonce)
	if !ok || nonce == "" {
		// Defense in depth: authorize() should have guaranteed a nonce.
		_ = socket.WriteClose(closePolicyViolation, []byte("missing nonce"))
		return
	}

	connID, _ := loadSession[string](socket.Session(), sessionKeyConnID)
	if connID == "" {
		connID = fmt.Sprintf("%p", socket)
	}

	_ = socket.SetDeadline(time.Now().Add(pingInterval + heartbeatWaitTimeout))

	room := h.getRoom(nonce)
	if err := room.join(connID, socket); err != nil {
		_ = socket.WriteClose(closePolicyViolation, []byte("join failed"))
		return
	}
	log.Printf("connected: nonce=%s connections=%d", nonceID(nonce), room.conns.Len())
}

func (h *hub) OnPing(socket *gws.Conn, payload []byte) {
	_ = socket.SetDeadline(time.Now().Add(pingInterval + heartbeatWaitTimeout))
	_ = socket.WritePong(payload)
}

func (h *hub) OnPong(socket *gws.Conn, payload []byte) {
	_ = socket.SetDeadline(time.Now().Add(pingInterval + heartbeatWaitTimeout))
}

func (h *hub) OnClose(socket *gws.Conn, err error) {
	nonce, _ := loadSession[string](socket.Session(), sessionKeyNonce)
	connID, _ := loadSession[string](socket.Session(), sessionKeyConnID)
	if connID == "" {
		connID = fmt.Sprintf("%p", socket)
	}

	if nonce != "" {
		if room, ok := h.rooms.Load(nonce); ok {
			if room.leave(connID, socket) {
				h.removeRoomIfEmpty(room)
			}
		}
	}

	if err != nil {
		log.Printf("disconnected: nonce=%s: %v", nonceID(nonce), err)
	} else {
		log.Printf("disconnected: nonce=%s", nonceID(nonce))
	}
}

func (h *hub) OnMessage(socket *gws.Conn, message *gws.Message) {
	defer message.Close()

	_ = socket.SetDeadline(time.Now().Add(pingInterval + heartbeatWaitTimeout))

	payload := message.Bytes()
	if len(payload) > maxMessageBytes {
		h.sendError(socket, "message too large")
		return
	}

	// Application-level keepalive for clients that cannot send ping frames.
	if bytes.Equal(payload, []byte("ping")) {
		_ = socket.WriteString("pong")
		return
	}

	var request clientBody
	if err := json.Unmarshal(payload, &request); err != nil {
		h.sendError(socket, "invalid request")
		return
	}

	if request.Type != requestCompile {
		h.sendError(socket, "unsupported request type")
		return
	}

	if !validateStylesheet(request.Stylesheet) {
		h.sendError(socket, "invalid stylesheet")
		return
	}

	nonce, _ := loadSession[string](socket.Session(), sessionKeyNonce)
	if nonce == "" {
		h.sendError(socket, "missing nonce")
		return
	}

	room := h.getRoom(nonce)
	ctx, started := room.beginCompile()
	if !started {
		// Another connection in this room is already compiling. It will
		// broadcast the chunks to this subscriber as well.
		return
	}
	go h.compileRoom(ctx, room, request.Stylesheet)
}

func (h *hub) getRoom(key string) *room {
	if current, ok := h.rooms.Load(key); ok {
		return current
	}

	h.mu.Lock()
	defer h.mu.Unlock()

	if current, ok := h.rooms.Load(key); ok {
		return current
	}
	created := newRoom(key)
	h.rooms.Store(key, created)
	return created
}

func (h *hub) removeRoomIfEmpty(room *room) {
	if room.conns.Len() != 0 {
		return
	}

	h.mu.Lock()
	defer h.mu.Unlock()

	if current, ok := h.rooms.Load(room.key); ok && current == room && room.conns.Len() == 0 {
		h.rooms.Delete(room.key)
	}
}

func (h *hub) closeAll() {
	h.rooms.Range(func(_ string, room *room) bool {
		var conns []subscriber
		room.mu.Lock()
		if room.cancel != nil {
			room.cancel()
		}
		room.conns.Range(func(_ string, conn subscriber) bool {
			conns = append(conns, conn)
			return true
		})
		room.mu.Unlock()

		for _, conn := range conns {
			_ = conn.WriteClose(closeGoingAway, []byte("server shutting down"))
		}
		return true
	})
}

func (h *hub) sendError(socket *gws.Conn, message string) {
	if err := h.send(socket, serverResponse{Type: responseError, Message: message}); err != nil {
		log.Printf("send error: nonce=%s: %v", nonceOf(socket), err)
	}
}

func (h *hub) send(socket *gws.Conn, response serverResponse) error {
	data, err := json.Marshal(response)
	if err != nil {
		return fmt.Errorf("marshal response: %w", err)
	}
	if err := socket.WriteMessage(gws.OpcodeText, data); err != nil {
		return fmt.Errorf("write message: %w", err)
	}
	return nil
}

func (h *hub) handleAuth(r *http.Request, session gws.SessionStorage) bool {
	nonce := r.URL.Query().Get("nonce")
	if !noncePattern.MatchString(nonce) {
		log.Printf("rejected connection from %s: invalid nonce", r.RemoteAddr)
		return false
	}
	if _, exists := session.Load(sessionKeyNonce); exists {
		return false
	}
	session.Store(sessionKeyNonce, nonce)

	connID := strings.TrimSpace(r.Header.Get("Sec-WebSocket-Key"))
	if connID == "" {
		connID = fmt.Sprintf("%d", time.Now().UnixNano())
	}
	session.Store(sessionKeyConnID, connID)
	return true
}

func (h *hub) authorized(r *http.Request) bool {
	if h.token == "" {
		return true
	}
	const prefix = "Bearer "
	header := r.Header.Get("Authorization")
	if !strings.HasPrefix(header, prefix) {
		return false
	}
	got := strings.TrimSpace(strings.TrimPrefix(header, prefix))
	return subtle.ConstantTimeCompare([]byte(got), []byte(h.token)) == 1
}

func (h *hub) handleHealthz(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		w.Header().Set("Allow", http.MethodGet)
		writeJSON(w, http.StatusMethodNotAllowed, errorResponse{Error: "method not allowed"})
		return
	}
	if err := healthStatus(); err != nil {
		http.Error(w, err.Error(), http.StatusServiceUnavailable)
		return
	}
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write([]byte("ok"))
}

func (h *hub) handleCompile(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		w.Header().Set("Allow", http.MethodPost)
		writeJSON(w, http.StatusMethodNotAllowed, errorResponse{Error: "method not allowed"})
		return
	}
	if !h.authorized(r) {
		writeJSON(w, http.StatusUnauthorized, errorResponse{Error: "unauthorized"})
		return
	}

	r.Body = http.MaxBytesReader(w, r.Body, int64(maxMessageBytes))
	var request clientBody
	if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
		writeJSON(w, http.StatusBadRequest, errorResponse{Error: "invalid request"})
		return
	}
	if request.Type != "" && request.Type != requestCompile {
		writeJSON(w, http.StatusBadRequest, errorResponse{Error: "unsupported request type"})
		return
	}
	if !validateStylesheet(request.Stylesheet) {
		writeJSON(w, http.StatusBadRequest, errorResponse{Error: "invalid stylesheet"})
		return
	}

	if !h.tryAcquire() {
		writeJSON(w, http.StatusTooManyRequests, errorResponse{Error: errCompilerBusy.Error()})
		return
	}
	defer h.release()

	dir, err := os.MkdirTemp("", "tailwindcss-http-*")
	if err != nil {
		log.Printf("create compile workspace: %v", err)
		writeJSON(w, http.StatusInternalServerError, errorResponse{Error: "compilation failed"})
		return
	}
	defer os.RemoveAll(dir)

	inputPath, err := prepareCompileInput(dir, request.Stylesheet)
	if err != nil {
		log.Printf("write compile input: %v", err)
		writeJSON(w, http.StatusInternalServerError, errorResponse{Error: "compilation failed"})
		return
	}
	defer removeFile(inputPath)

	outputPath, err := compile(r.Context(), inputPath, dir)
	if err != nil {
		log.Printf("compile failed: %v", err)
		writeJSON(w, http.StatusInternalServerError, errorResponse{Error: "compilation failed"})
		return
	}
	defer removeFile(outputPath)

	if err := writeCompiledJSON(w, outputPath, maxOutputBytes); err != nil {
		log.Printf("stream compile output: %v", err)
	}
}

func newRoom(key string) *room {
	return &room{
		key:   key,
		conns: gws.NewConcurrentMap[string, subscriber](),
	}
}

// join sends the already-streamed CSS to a late subscriber before adding it to
// the broadcast set. The room mutex ensures no chunk is missed or duplicated.
func (r *room) join(connID string, conn subscriber) error {
	r.mu.Lock()
	defer r.mu.Unlock()

	if r.compiling && len(r.chunks) > 0 {
		data, err := json.Marshal(serverResponse{
			Type: responseChunk,
			Css:  strings.Join(r.chunks, ""),
		})
		if err != nil {
			return fmt.Errorf("marshal snapshot: %w", err)
		}
		if err := conn.WriteMessage(gws.OpcodeText, data); err != nil {
			return fmt.Errorf("write snapshot: %w", err)
		}
	}

	r.conns.Store(connID, conn)
	return nil
}

func (r *room) leave(connID string, conn subscriber) bool {
	r.mu.Lock()
	defer r.mu.Unlock()

	if current, ok := r.conns.Load(connID); ok && current == conn {
		r.conns.Delete(connID)
	}

	empty := r.conns.Len() == 0
	if empty && r.cancel != nil {
		r.cancel()
		r.cancel = nil
	}
	return empty
}

func (r *room) beginCompile() (context.Context, bool) {
	r.mu.Lock()
	defer r.mu.Unlock()

	if r.compiling || r.conns.Len() == 0 {
		return nil, false
	}

	ctx, cancel := context.WithCancel(context.Background())
	r.compiling = true
	r.chunks = nil
	r.cancel = cancel
	return ctx, true
}

func (r *room) appendAndBroadcast(chunk string) {
	r.mu.Lock()
	defer r.mu.Unlock()

	if !r.compiling {
		return
	}
	r.chunks = append(r.chunks, chunk)

	data, err := json.Marshal(serverResponse{Type: responseChunk, Css: chunk})
	if err != nil {
		log.Printf("marshal chunk: %v", err)
		return
	}
	r.broadcastLocked(gws.OpcodeText, data)
}

func (r *room) broadcastMessage(response serverResponse) {
	data, err := json.Marshal(response)
	if err != nil {
		log.Printf("marshal room response: %v", err)
		return
	}

	r.mu.Lock()
	defer r.mu.Unlock()

	if !r.compiling {
		return
	}
	r.broadcastLocked(gws.OpcodeText, data)
}

func (r *room) broadcastLocked(opcode gws.Opcode, payload []byte) {
	r.conns.Range(func(_ string, conn subscriber) bool {
		_ = conn.SetDeadline(time.Now().Add(pingInterval + heartbeatWaitTimeout))
		if err := conn.WriteMessage(opcode, payload); err != nil {
			log.Printf("broadcast to room %s: %v", nonceID(r.key), err)
		}
		return true
	})
}

func (r *room) finishCompile() {
	r.mu.Lock()
	defer r.mu.Unlock()

	r.compiling = false
	r.chunks = nil
	if r.cancel != nil {
		r.cancel()
		r.cancel = nil
	}
}

func (h *hub) compileRoom(ctx context.Context, room *room, stylesheet string) {
	if !h.tryAcquire() {
		room.broadcastMessage(serverResponse{
			Type:    responseError,
			Message: errCompilerBusy.Error(),
		})
		room.finishCompile()
		return
	}
	defer h.release()

	dir, err := os.MkdirTemp("", "tailwindcss-room-*")
	if err != nil {
		log.Printf("create room workspace: %v", err)
		room.broadcastMessage(serverResponse{Type: responseError, Message: "compilation failed"})
		room.finishCompile()
		return
	}
	defer os.RemoveAll(dir)

	inputPath, err := prepareCompileInput(dir, stylesheet)
	if err != nil {
		log.Printf("write room input: %v", err)
		room.broadcastMessage(serverResponse{Type: responseError, Message: "compilation failed"})
		room.finishCompile()
		return
	}
	defer removeFile(inputPath)

	outputPath, err := compile(ctx, inputPath, dir)
	if err != nil {
		if ctx.Err() == nil {
			log.Printf("room compile failed: %v", err)
			room.broadcastMessage(serverResponse{Type: responseError, Message: "compilation failed"})
		}
		room.finishCompile()
		return
	}
	defer removeFile(outputPath)

	file, err := os.Open(outputPath)
	if err != nil {
		log.Printf("open room output: %v", err)
		room.broadcastMessage(serverResponse{Type: responseError, Message: "compilation failed"})
		room.finishCompile()
		return
	}
	defer file.Close()

	if info, statErr := file.Stat(); statErr == nil && info.Size() > maxOutputBytes {
		log.Printf("room output exceeds %d bytes", maxOutputBytes)
		room.broadcastMessage(serverResponse{Type: responseError, Message: "compilation failed"})
		room.finishCompile()
		return
	}

	err = forEachUTF8Chunk(file, outputChunkSize, func(chunk string) error {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		room.appendAndBroadcast(chunk)
		return nil
	})
	if err != nil {
		if ctx.Err() == nil {
			log.Printf("stream room output: %v", err)
			room.broadcastMessage(serverResponse{Type: responseError, Message: "compilation failed"})
		}
		room.finishCompile()
		return
	}

	if ctx.Err() != nil {
		room.finishCompile()
		return
	}
	room.broadcastMessage(serverResponse{Type: responseDone})
	room.finishCompile()
}

func (h *hub) tryAcquire() bool {
	select {
	case h.slots <- struct{}{}:
		return true
	default:
		return false
	}
}

func (h *hub) release() {
	<-h.slots
}

func writeJSON(w http.ResponseWriter, status int, payload any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	if err := json.NewEncoder(w).Encode(payload); err != nil {
		log.Printf("write json response: %v", err)
	}
}

func nonceOf(socket *gws.Conn) string {
	nonce, _ := loadSession[string](socket.Session(), sessionKeyNonce)
	return nonceID(nonce)
}

func loadSession[T any](session gws.SessionStorage, key string) (T, bool) {
	value, ok := session.Load(key)
	if !ok || value == nil {
		var zero T
		return zero, false
	}
	typed, ok := value.(T)
	return typed, ok
}

// nonceID returns a short, log-safe identifier for a nonce. The full nonce is
// a bearer identifier and must not be written to logs.
func nonceID(nonce string) string {
	const prefix = 8
	if len(nonce) <= prefix {
		return nonce
	}
	return nonce[:prefix] + "..."
}

func validateStylesheet(stylesheet string) bool {
	return validateStylesheetLimit(stylesheet, maxStylesheetBytes)
}

func validateStylesheetLimit(stylesheet string, limit int) bool {
	if len(stylesheet) == 0 || len(stylesheet) > limit {
		return false
	}

	lexer := css.NewLexer(bytes.NewBufferString(stylesheet))
	for {
		token, _ := lexer.Next()
		if token != css.ErrorToken {
			continue
		}
		err := lexer.Err()
		return err == nil || errors.Is(err, io.EOF)
	}
}

// compile runs tailwindcss and returns the path of the generated stylesheet.
func compile(ctx context.Context, inputPath, dir string) (string, error) {
	output, err := os.CreateTemp(dir, "output-*.css")
	if err != nil {
		return "", fmt.Errorf("create output file: %w", err)
	}
	outputPath := output.Name()
	if err := output.Close(); err != nil {
		removeFile(outputPath)
		return "", fmt.Errorf("close output file: %w", err)
	}

	timeoutCtx, cancel := context.WithTimeout(ctx, compileTimeout)
	defer cancel()

	cmd := exec.CommandContext(timeoutCtx, tailwindBinary,
		"-i", inputPath,
		"-o", outputPath,
		"--minify",
	)
	var stderr bytes.Buffer
	cmd.Stderr = &stderr

	if err := cmd.Run(); err != nil {
		removeFile(outputPath)
		return "", fmt.Errorf("tailwindcss: %w: %s", err, strings.TrimSpace(stderr.String()))
	}
	return outputPath, nil
}

// forEachUTF8Chunk streams a reader as chunks of at most size bytes without
// splitting multi-byte UTF-8 sequences. Every emitted string is therefore safe
// to JSON-encode or send as a WebSocket text frame.
func forEachUTF8Chunk(r io.Reader, size int, emit func(string) error) error {
	reader := bufio.NewReader(r)
	var chunk bytes.Buffer
	for {
		runeValue, _, err := reader.ReadRune()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return err
		}
		chunk.WriteRune(runeValue)
		if chunk.Len() >= size {
			if err := emit(chunk.String()); err != nil {
				return err
			}
			chunk.Reset()
		}
	}
	if chunk.Len() > 0 {
		return emit(chunk.String())
	}
	return nil
}

// writeCompiledJSON streams the compiled stylesheet from disk as a JSON
// object. It never holds the whole output in memory.
func writeCompiledJSON(w http.ResponseWriter, path string, limit int64) error {
	info, err := os.Stat(path)
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, errorResponse{Error: "compilation failed"})
		return fmt.Errorf("stat output: %w", err)
	}
	if info.Size() > limit {
		writeJSON(w, http.StatusInternalServerError, errorResponse{Error: "compilation failed"})
		return fmt.Errorf("output exceeds %d bytes", limit)
	}

	file, err := os.Open(path)
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, errorResponse{Error: "compilation failed"})
		return fmt.Errorf("open output: %w", err)
	}
	defer file.Close()

	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(http.StatusOK)

	if _, err := io.WriteString(w, `{"stylesheet":"`); err != nil {
		return fmt.Errorf("write response prefix: %w", err)
	}

	err = forEachUTF8Chunk(file, outputChunkSize, func(chunk string) error {
		encoded, marshalErr := json.Marshal(chunk)
		if marshalErr != nil {
			return fmt.Errorf("encode chunk: %w", marshalErr)
		}
		if _, writeErr := w.Write(encoded[1 : len(encoded)-1]); writeErr != nil {
			return fmt.Errorf("write chunk: %w", writeErr)
		}
		return nil
	})
	if err != nil {
		return err
	}

	if _, err := io.WriteString(w, `"}`); err != nil {
		return fmt.Errorf("write response suffix: %w", err)
	}
	return nil
}

func prepareCompileInput(dir, stylesheet string) (string, error) {
	prepared, err := prepareStylesheet(dir, stylesheet)
	if err != nil {
		return "", err
	}
	return writeTempFile(dir, "input-*.css", prepared)
}

// prepareStylesheet points daisyUI at the bundled plugin files and copies those
// files into the compile workspace so the input stylesheet can load them by a
// path relative to the temporary file.
func prepareStylesheet(dir, stylesheet string) (string, error) {
	const (
		pluginDirective = `@plugin "daisyui"`
		themeDirective  = `@plugin "daisyui/theme"`
		pluginPath      = `@plugin "./daisyui.mjs"`
		themePath       = `@plugin "./daisyui-theme.mjs"`
		sourceNot       = `@source not "./daisyui{,*}.mjs";`
	)

	if !strings.Contains(stylesheet, pluginDirective) &&
		!strings.Contains(stylesheet, themeDirective) {
		return stylesheet, nil
	}

	for _, name := range []string{daisyUIPluginFile, daisyUIThemePluginFile} {
		src := filepath.Join(daisyUIPluginDir, name)
		dst := filepath.Join(dir, name)
		if err := copyFile(src, dst); err != nil {
			return "", fmt.Errorf("copy daisyUI plugin %s: %w", name, err)
		}
	}

	stylesheet = strings.ReplaceAll(stylesheet, themeDirective, themePath)
	stylesheet = strings.ReplaceAll(stylesheet, pluginDirective, pluginPath)
	if !strings.Contains(stylesheet, sourceNot) {
		stylesheet = strings.Replace(stylesheet, pluginPath, sourceNot+"\n"+pluginPath, 1)
	}
	return stylesheet, nil
}

func copyFile(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()

	out, err := os.Create(dst)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		return err
	}
	return out.Close()
}

func writeTempFile(dir, pattern, data string) (string, error) {
	file, err := os.CreateTemp(dir, pattern)
	if err != nil {
		return "", err
	}
	path := file.Name()

	if _, err := file.WriteString(data); err != nil {
		file.Close()
		removeFile(path)
		return "", err
	}
	if err := file.Close(); err != nil {
		removeFile(path)
		return "", err
	}
	return path, nil
}

func removeFile(path string) {
	if err := os.Remove(path); err != nil && !errors.Is(err, os.ErrNotExist) {
		log.Printf("remove %q: %v", path, err)
	}
}
