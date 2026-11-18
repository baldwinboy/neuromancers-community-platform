package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"regexp"
	"strings"
	"syscall"
	"time"
	"unicode/utf8"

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
	compileTimeout = 30 * time.Second

	// WebSocket close codes (RFC 6455).
	closeNormalClosure   = 1000
	closeGoingAway       = 1001
	closePolicyViolation = 1008

	// Session storage keys.
	sessionKeyNonce  = "nonce"
	sessionKeyTmpDir = "tmpDir"

	defaultTailwindBinary = "/usr/local/bin/tailwindcss"
)

var noncePattern = regexp.MustCompile(`^[A-Za-z0-9_-]{22,128}$`)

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

type app struct {
	sessions *gws.ConcurrentMap[string, *gws.Conn]
}

func main() {
	runServer()
}

func runServer() {
	if _, err := exec.LookPath(defaultTailwindBinary); err != nil {
		log.Printf("TailwindCSS binary not found: %s", err)
		return
	}

	application := &app{
		sessions: gws.NewConcurrentMap[string, *gws.Conn](),
	}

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

	_, cancel := context.WithTimeout(context.Background(), heartbeatWaitTimeout)
	defer cancel()

	application.closeAll()
}

func (a *app) OnOpen(socket *gws.Conn) {
	nonce, ok := loadSession[string](socket.Session(), sessionKeyNonce)
	if !ok || nonce == "" {
		// Defense in depth: authorize() should have guaranteed a nonce.
		_ = socket.WriteClose(closePolicyViolation, []byte("missing nonce"))
		return
	}

	a.register(nonce, socket)
	_ = socket.SetDeadline(time.Now().Add(pingInterval + heartbeatWaitTimeout))
	log.Printf("connected: nonce=%s", nonceID(nonce))
}

func (a *app) OnPing(socket *gws.Conn, payload []byte) {
	_ = socket.SetDeadline(time.Now().Add(pingInterval + heartbeatWaitTimeout))
	_ = socket.WritePong(payload)
}

func (a *app) OnPong(socket *gws.Conn, payload []byte) {
	_ = socket.SetDeadline(time.Now().Add(pingInterval + heartbeatWaitTimeout))
}

func (a *app) OnMessage(socket *gws.Conn, message *gws.Message) {
	defer message.Close()

	_ = socket.SetDeadline(time.Now().Add(pingInterval + heartbeatWaitTimeout))

	payload := message.Bytes()
	if len(payload) > maxMessageBytes {
		a.sendError(socket, "message too large")
		return
	}

	// Application-level keepalive.
	if bytes.Equal(payload, []byte("ping")) {
		_ = socket.WriteString("pong")
		return
	}

	var request clientBody
	if err := json.Unmarshal(payload, &request); err != nil {
		a.sendError(socket, "invalid request")
		return
	}

	if request.Type != requestCompile {
		a.sendError(socket, "unsupported request type")
		return
	}

	if !validateStylesheet(request.Stylesheet) {
		a.sendError(socket, "invalid stylesheet")
		return
	}

	if err := a.compileAndStream(socket, request.Stylesheet); err != nil {
		log.Printf("compile failed: nonce=%s: %v", nonceOf(socket), err)
		a.sendError(socket, "compilation failed")
	}
}

func (a *app) OnClose(socket *gws.Conn, err error) {
	nonce, _ := loadSession[string](socket.Session(), sessionKeyNonce)

	// Only remove the map entry when it still belongs to this connection;
	// a replacement connection may already have taken over the nonce.
	if current, ok := a.sessions.Load(nonce); ok && current == socket {
		a.sessions.Delete(nonce)
	}

	cleanupWorkspace(socket.Session())

	if err != nil {
		log.Printf("disconnected: nonce=%s: %v", nonceID(nonce), err)
	} else {
		log.Printf("disconnected: nonce=%s", nonceID(nonce))
	}
}

func (a *app) handleAuth(r *http.Request, session gws.SessionStorage) bool {
	nonce := r.URL.Query().Get("nonce")
	if !noncePattern.MatchString(nonce) {
		log.Printf("rejected connection from %s: invalid nonce", r.RemoteAddr)
		return false
	}
	if _, exists := session.Load(sessionKeyNonce); exists {
		return false
	}
	session.Store(sessionKeyNonce, nonce)
	return true
}

// register claims the nonce for socket, closing any previous connection that
// used the same nonce.
func (a *app) register(nonce string, socket *gws.Conn) {
	previous, loaded := a.sessions.Load(nonce)
	if !loaded || previous == socket {
		return
	}
	_ = previous.WriteClose(closeNormalClosure, []byte("connection replaced"))
	a.sessions.Store(nonce, socket)
}

func (a *app) sendError(socket *gws.Conn, message string) {
	if err := a.send(socket, serverResponse{Type: responseError, Message: message}); err != nil {
		log.Printf("send error: nonce=%s: %v", nonceOf(socket), err)
	}
}

func (a *app) send(socket *gws.Conn, response serverResponse) error {
	data, err := json.Marshal(response)
	if err != nil {
		return fmt.Errorf("marshal response: %w", err)
	}
	if err := socket.WriteMessage(gws.OpcodeText, data); err != nil {
		return fmt.Errorf("write message: %w", err)
	}
	return nil
}

// closeAll closes all live connections and releases their workspaces.
func (a *app) closeAll() {
	a.sessions.Range(func(_ string, socket *gws.Conn) bool {
		cleanupWorkspace(socket.Session())
		_ = socket.WriteClose(closeGoingAway, []byte("server shutting down"))
		return true
	})
}

func cleanupWorkspace(session gws.SessionStorage) {
	dir, ok := loadSession[string](session, sessionKeyTmpDir)
	if !ok || dir == "" {
		return
	}
	// Delete the key first so cleanup is idempotent when called from both
	// OnClose and closeAll.
	session.Delete(sessionKeyTmpDir)

	if err := os.RemoveAll(dir); err != nil {
		log.Printf("cleanup %q: %v", dir, err)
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
	if len(stylesheet) == 0 || len(stylesheet) > maxStylesheetBytes {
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

func (a *app) compileAndStream(socket *gws.Conn, stylesheet string) error {
	dir, err := a.workspace(socket.Session())
	if err != nil {
		return fmt.Errorf("create workspace: %w", err)
	}

	inputPath, err := writeTempFile(dir, "input-*.css", stylesheet)
	if err != nil {
		return fmt.Errorf("write stylesheet: %w", err)
	}
	defer removeFile(inputPath)

	outputPath, err := a.compile(inputPath, dir)
	if err != nil {
		return err
	}
	defer removeFile(outputPath)

	data, err := readLimitedFile(outputPath, maxOutputBytes)
	if err != nil {
		return fmt.Errorf("read output: %w", err)
	}

	for _, chunk := range chunkUTF8(data, outputChunkSize) {
		if err := a.send(socket, serverResponse{Type: responseChunk, Css: string(chunk)}); err != nil {
			return err
		}
	}

	return a.send(socket, serverResponse{Type: responseDone})
}

// workspace returns the per-connection temporary directory, creating it on
// first use.
func (a *app) workspace(session gws.SessionStorage) (string, error) {
	if dir, ok := loadSession[string](session, sessionKeyTmpDir); ok && dir != "" {
		if info, err := os.Stat(dir); err == nil && info.IsDir() {
			return dir, nil
		}
	}
	dir, err := os.MkdirTemp("", "tailwindcss-*")
	if err != nil {
		return "", err
	}
	session.Store(sessionKeyTmpDir, dir)
	return dir, nil
}

// compile runs tailwindcss and returns the path of the generated stylesheet.
func (a *app) compile(inputPath, dir string) (string, error) {
	output, err := os.CreateTemp(dir, "output-*.css")
	if err != nil {
		return "", fmt.Errorf("create output file: %w", err)
	}
	outputPath := output.Name()
	if err := output.Close(); err != nil {
		removeFile(outputPath)
		return "", fmt.Errorf("close output file: %w", err)
	}

	ctx, cancel := context.WithTimeout(context.Background(), compileTimeout)
	defer cancel()

	cmd := exec.CommandContext(ctx, defaultTailwindBinary,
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

func readLimitedFile(path string, limit int64) ([]byte, error) {
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()

	data, err := io.ReadAll(io.LimitReader(file, limit+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > limit {
		return nil, fmt.Errorf("output exceeds %d bytes", limit)
	}
	return data, nil
}

// chunkUTF8 splits data into chunks of at most size bytes without breaking
// multi-byte UTF-8 sequences, so every chunk remains valid for JSON encoding.
func chunkUTF8(data []byte, size int) [][]byte {
	chunks := make([][]byte, 0, (len(data)+size-1)/size)
	for len(data) > 0 {
		n := size
		if n > len(data) {
			n = len(data)
		}
		if n < len(data) {
			for n > 0 && !utf8.RuneStart(data[n]) {
				n--
			}
			if n == 0 {
				n = size
			}
		}
		chunks = append(chunks, data[:n])
		data = data[n:]
	}
	return chunks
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
