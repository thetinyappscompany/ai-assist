// wa-gateway — a small multi-session WhatsApp service built on whatsmeow.
//
// It is the data plane for the WA Gateway Frappe app: Frappe owns instances,
// credentials and logs; this process owns the live WhatsApp sessions. It binds
// to localhost only and every endpoint requires the shared node secret, because
// anything that can reach it can send messages as any paired number.
//
//	POST /session/{id}/connect   start (or resume) a session; returns a QR to scan
//	POST /session/{id}/send      send a text or media message
//	POST /session/{id}/logout    unlink the device and forget the session
//	GET  /session/{id}/status    connection state
//	GET  /health                 process + session summary
package main

import (
	"bytes"
	"context"
	"crypto/subtle"
	"database/sql"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"log"
	"math/rand"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"

	"go.mau.fi/whatsmeow"
	waE2E "go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/store/sqlstore"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/proto"

	_ "modernc.org/sqlite"
)

type Session struct {
	ID       string
	Client   *whatsmeow.Client
	QR       string
	mu       sync.Mutex
	sendMu   sync.Mutex
	lastSend time.Time
	typingMu sync.Mutex
	typing   map[string]chan struct{} // chat JID -> stop channel for its keepalive
}

// minSendGap is the floor between two outbound messages on one number, before
// jitter. Operators in this segment publish guidance from 15s up to one message
// every five minutes; this is a deliberately conservative default that callers
// can still exceed by queueing.
const minSendGap = 4 * time.Second

// maxVoiceBytes caps what we will pull down and hold in memory for one message.
// WhatsApp voice notes are Opus at roughly 1 KB/s, so this is ~16 minutes —
// far beyond anything someone dictates at an ERP, and a hard stop against a
// crafted message trying to exhaust the node.
const maxVoiceBytes = 1 << 20

// pace blocks until enough time has passed since this session's last send, plus
// a random 0-2s so the cadence is not machine-regular.
func (s *Session) pace() {
	s.sendMu.Lock()
	defer s.sendMu.Unlock()
	gap := minSendGap + time.Duration(rand.Int63n(int64(2*time.Second)))
	if wait := gap - time.Since(s.lastSend); wait > 0 {
		time.Sleep(wait)
	}
	s.lastSend = time.Now()
}

type Gateway struct {
	container *sqlstore.Container
	db        *sql.DB
	sessions  map[string]*Session
	mu        sync.RWMutex

	frappeURL    string
	incomingPath string
	eventPath    string
	nodeSecret   string
	log          waLog.Logger
}

// withPragmas guarantees every pooled connection gets the settings that must be
// set per-connection. Missing busy_timeout is the difference between a write
// waiting for the lock and an incoming WhatsApp message being discarded.
func withPragmas(dsn string) string {
	required := map[string]string{
		"busy_timeout": "_pragma=busy_timeout(15000)",
		"foreign_keys": "_pragma=foreign_keys(1)",
		"synchronous":  "_pragma=synchronous(1)",
	}
	sep := "?"
	if strings.Contains(dsn, "?") {
		sep = "&"
	}
	for name, frag := range required {
		if strings.Contains(dsn, name) {
			continue
		}
		dsn += sep + frag
		sep = "&"
	}
	return dsn
}

func env(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

func main() {
	var (
		addr       = env("WA_LISTEN", "127.0.0.1:8088")
		dbPath     = withPragmas(env("WA_DB", "file:wa_sessions.db"))
		frappeURL  = strings.TrimRight(env("WA_FRAPPE_URL", "http://127.0.0.1:8000"), "/")
		nodeSecret = os.Getenv("WA_NODE_SECRET")
		// One node serves many customer sites, and it cannot know which site a
		// session belongs to: the session id says, and only the control plane
		// can read it. So events go to the control plane, which hands each one
		// to the site that owns it. A node run beside a single site can still
		// point these straight at that site.
		incomingPath = env("WA_INCOMING_PATH", "/api/method/ai_assist_control.whatsapp.wa_incoming")
		eventPath    = env("WA_EVENT_PATH", "/api/method/ai_assist_control.whatsapp.wa_session_event")
	)
	if nodeSecret == "" {
		log.Fatal("WA_NODE_SECRET is required — refusing to start an unauthenticated gateway")
	}

	logger := waLog.Stdout("wa-gateway", "INFO", true)
	db, err := sql.Open("sqlite", dbPath)
	if err != nil {
		log.Fatalf("open session store: %v", err)
	}
	// SQLite takes a write lock for the whole database. whatsmeow writes session
	// state from several goroutines at once (one per chat), so without WAL and a
	// busy timeout the driver returns SQLITE_BUSY and the message is DROPPED --
	// it surfaces as "failed to decrypt prekey message: database is locked".
	// Writers now wait for the lock instead of failing.
	db.SetMaxOpenConns(4)
	// journal_mode is stored in the database file, so setting it once is enough.
	// busy_timeout is NOT: it is per-connection, which is why it belongs in the
	// DSN above rather than here -- an Exec would only configure whichever
	// pooled connection happened to serve it, and the rest would still fail
	// instantly with SQLITE_BUSY and drop the message.
	if _, err := db.Exec("PRAGMA journal_mode=WAL"); err != nil {
		log.Printf("warning: journal_mode=WAL: %v", err)
	}
	container := sqlstore.NewWithDB(db, "sqlite3", logger)
	if err := container.Upgrade(context.Background()); err != nil {
		log.Fatalf("upgrade session store: %v", err)
	}
	if _, err := db.Exec(`CREATE TABLE IF NOT EXISTS instance_map (
		instance TEXT PRIMARY KEY, jid TEXT NOT NULL)`); err != nil {
		log.Fatalf("instance_map: %v", err)
	}

	gw := &Gateway{
		container: container, db: db, sessions: map[string]*Session{},
		frappeURL: frappeURL, nodeSecret: nodeSecret, log: logger,
		incomingPath: incomingPath, eventPath: eventPath,
	}
	gw.restoreAll()

	mux := http.NewServeMux()
	mux.HandleFunc("/health", gw.auth(gw.handleHealth))
	mux.HandleFunc("/session/", gw.auth(gw.handleSession))

	log.Printf("wa-gateway listening on %s (frappe: %s)", addr, frappeURL)
	srv := &http.Server{Addr: addr, Handler: mux, ReadTimeout: 30 * time.Second, WriteTimeout: 90 * time.Second}
	log.Fatal(srv.ListenAndServe())
}

// auth gates every endpoint on the shared node secret, compared in constant time.
func (g *Gateway) auth(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		got := r.Header.Get("X-Node-Secret")
		if subtle.ConstantTimeCompare([]byte(got), []byte(g.nodeSecret)) != 1 {
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}
		next(w, r)
	}
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

// ── routing ──────────────────────────────────────────────────────────────────
func (g *Gateway) handleSession(w http.ResponseWriter, r *http.Request) {
	// /session/{id}/{action}
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/session/"), "/"), "/")
	if len(parts) < 2 {
		http.Error(w, "bad path", http.StatusBadRequest)
		return
	}
	id, action := parts[0], parts[1]
	switch action {
	case "connect":
		g.handleConnect(w, r, id)
	case "send":
		g.handleSend(w, r, id)
	case "typing":
		g.handleTyping(w, r, id)
	case "logout":
		g.handleLogout(w, r, id)
	case "status":
		g.handleStatus(w, r, id)
	default:
		http.Error(w, "unknown action", http.StatusNotFound)
	}
}

func (g *Gateway) handleHealth(w http.ResponseWriter, r *http.Request) {
	g.mu.RLock()
	defer g.mu.RUnlock()
	out := map[string]any{"ok": true, "sessions": map[string]string{}}
	for id, s := range g.sessions {
		state := "disconnected"
		if s.Client != nil && s.Client.IsConnected() {
			state = "connected"
		}
		out["sessions"].(map[string]string)[id] = state
	}
	writeJSON(w, http.StatusOK, out)
}

func (g *Gateway) handleStatus(w http.ResponseWriter, r *http.Request, id string) {
	s := g.get(id)
	if s == nil || s.Client == nil {
		writeJSON(w, http.StatusOK, map[string]any{"status": "Disconnected"})
		return
	}
	status := "Disconnected"
	var phone string
	if s.Client.IsConnected() && s.Client.IsLoggedIn() {
		status = "Connected"
		if s.Client.Store.ID != nil {
			phone = s.Client.Store.ID.User
		}
	} else if s.QR != "" {
		status = "Pairing"
	}
	writeJSON(w, http.StatusOK, map[string]any{"status": status, "phone_number": phone, "qr": s.QR})
}

// ── session lifecycle ────────────────────────────────────────────────────────
func (g *Gateway) get(id string) *Session {
	g.mu.RLock()
	defer g.mu.RUnlock()
	return g.sessions[id]
}

func (g *Gateway) put(id string, s *Session) {
	g.mu.Lock()
	g.sessions[id] = s
	g.mu.Unlock()
}

// restoreAll brings previously paired sessions back up on boot. Without this a
// restart would silently stop delivering messages until someone re-paired.
func (g *Gateway) restoreAll() {
	rows, err := g.db.Query(`SELECT instance, jid FROM instance_map`)
	if err != nil {
		log.Printf("restore: %v", err)
		return
	}
	// Drain the cursor before touching the database again: the per-device work
	// below issues its own queries, and holding a cursor across them can stall
	// on a pool this small.
	type pair struct{ instance, jid string }
	var found []pair
	for rows.Next() {
		var instance, jidStr string
		if err := rows.Scan(&instance, &jidStr); err != nil {
			continue
		}
		found = append(found, pair{instance, jidStr})
	}
	rows.Close()

	for _, p := range found {
		instance, jidStr := p.instance, p.jid
		jid, err := types.ParseJID(jidStr)
		if err != nil {
			continue
		}
		device, err := g.container.GetDevice(context.Background(), jid)
		if err != nil || device == nil {
			log.Printf("restore %s: no device for %s", instance, jidStr)
			continue
		}
		s := &Session{ID: instance, Client: whatsmeow.NewClient(device, g.log), typing: map[string]chan struct{}{}}
		g.attach(s)
		g.put(instance, s)
		if err := s.Client.Connect(); err != nil {
			log.Printf("restore %s: connect: %v", instance, err)
			continue
		}
		log.Printf("restored session %s (%s)", instance, jidStr)
	}
}

func (g *Gateway) handleConnect(w http.ResponseWriter, r *http.Request, id string) {
	if s := g.get(id); s != nil && s.Client != nil && s.Client.IsLoggedIn() {
		writeJSON(w, http.StatusOK, map[string]any{"status": "Connected", "already": true})
		return
	}
	device := g.container.NewDevice()
	client := whatsmeow.NewClient(device, g.log)
	s := &Session{ID: id, Client: client, typing: map[string]chan struct{}{}}
	g.attach(s)
	g.put(id, s)

	qrChan, err := client.GetQRChannel(context.Background())
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	if err := client.Connect(); err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}

	// Hand the first QR back to the caller, then keep consuming the channel so
	// refreshed codes reach Frappe until the scan succeeds.
	first := make(chan string, 1)
	go func() {
		for evt := range qrChan {
			switch evt.Event {
			case "code":
				s.mu.Lock()
				s.QR = evt.Code
				s.mu.Unlock()
				select {
				case first <- evt.Code:
				default:
				}
				g.notify(map[string]any{"instance": id, "status": "Pairing", "qr": evt.Code})
			case "success":
				s.mu.Lock()
				s.QR = ""
				s.mu.Unlock()
				g.persistJID(id, client)
				g.notify(map[string]any{"instance": id, "status": "Connected",
					"phone_number": jidUser(client), "qr": ""})
			default:
				g.notify(map[string]any{"instance": id, "status": "Disconnected", "qr": ""})
			}
		}
	}()

	select {
	case code := <-first:
		writeJSON(w, http.StatusOK, map[string]any{"status": "Pairing", "qr": code})
	case <-time.After(20 * time.Second):
		writeJSON(w, http.StatusOK, map[string]any{"status": "Pairing", "qr": ""})
	}
}

func jidUser(c *whatsmeow.Client) string {
	if c != nil && c.Store != nil && c.Store.ID != nil {
		return c.Store.ID.User
	}
	return ""
}

func (g *Gateway) persistJID(instance string, c *whatsmeow.Client) {
	if c.Store == nil || c.Store.ID == nil {
		return
	}
	_, err := g.db.Exec(
		`INSERT INTO instance_map(instance, jid) VALUES(?, ?)
		 ON CONFLICT(instance) DO UPDATE SET jid=excluded.jid`,
		instance, c.Store.ID.String())
	if err != nil {
		log.Printf("persistJID %s: %v", instance, err)
	}
}

func (g *Gateway) handleLogout(w http.ResponseWriter, r *http.Request, id string) {
	s := g.get(id)
	if s != nil && s.Client != nil {
		_ = s.Client.Logout(context.Background())
		s.Client.Disconnect()
	}
	_, _ = g.db.Exec(`DELETE FROM instance_map WHERE instance = ?`, id)
	g.mu.Lock()
	delete(g.sessions, id)
	g.mu.Unlock()
	g.notify(map[string]any{"instance": id, "status": "Disconnected", "qr": ""})
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

// ── sending ──────────────────────────────────────────────────────────────────
type sendReq struct {
	To       string `json:"to"`
	Type     string `json:"type"`
	Text     string `json:"text"`
	MediaURL string `json:"media_url"`
	FileName string `json:"file_name"`
}

func (g *Gateway) handleSend(w http.ResponseWriter, r *http.Request, id string) {
	s := g.get(id)
	if s == nil || s.Client == nil || !s.Client.IsLoggedIn() {
		writeJSON(w, http.StatusConflict, map[string]any{"error": "session not connected"})
		return
	}
	var req sendReq
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "bad json"})
		return
	}
	jid, err := parseRecipient(req.To)
	if err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": err.Error()})
		return
	}

	// The reply is on its way, so the keepalive has done its job.
	g.setTyping(s, jid, false, 0)
	// Space sends out, with jitter. Mechanically-timed traffic is itself a
	// signal to WhatsApp's abuse detection; vendors operating at scale advise
	// seconds between messages, not milliseconds.
	s.pace()

	msg := &waE2E.Message{Conversation: proto.String(req.Text)}
	resp, err := s.Client.SendMessage(context.Background(), jid, msg)
	if err != nil {
		// Error 463 is WhatsApp's "reachout timelock": messages to NEW contacts
		// are refused while the session stays connected and looks healthy. Left
		// undetected it is a silent delivery failure, so surface it as state.
		if strings.Contains(err.Error(), "463") {
			g.notify(map[string]any{"instance": id, "restricted": true,
				"detail": "reachout timelock (463): messages to new contacts are being refused"})
			writeJSON(w, http.StatusTooManyRequests, map[string]any{
				"error":      err.Error(),
				"restricted": true,
				"detail":     "WhatsApp is refusing messages to new contacts on this number (error 463). Existing conversations still work. Slow down and let it recover.",
			})
			return
		}
		writeJSON(w, http.StatusBadGateway, map[string]any{"error": err.Error()})
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true, "id": resp.ID})
}

// parseRecipient accepts "919999999999" or a full JID.
func parseRecipient(to string) (types.JID, error) {
	to = strings.TrimSpace(to)
	if to == "" {
		return types.JID{}, fmt.Errorf("empty recipient")
	}
	if strings.ContainsAny(to, "@") {
		return types.ParseJID(to)
	}
	digits := strings.Map(func(r rune) rune {
		if r >= '0' && r <= '9' {
			return r
		}
		return -1
	}, to)
	if len(digits) < 8 {
		return types.JID{}, fmt.Errorf("recipient must be a full international number, e.g. 919999999999")
	}
	return types.NewJID(digits, types.DefaultUserServer), nil
}

// ── typing indicator ─────────────────────────────────────────────────────────
// WhatsApp expires "composing" after roughly 25 seconds, and an agent turn can
// outlast that. Rather than make the caller remember to re-ping, the node keeps
// it alive itself for a bounded TTL: Frappe says "I am working on a reply for
// this chat" once, and sending the reply (or the TTL) ends it. A bound matters —
// a crashed caller must not leave a number looking like it types forever.
func (g *Gateway) setTyping(s *Session, to types.JID, on bool, ttl time.Duration) {
	key := to.String()
	s.typingMu.Lock()
	if stop, ok := s.typing[key]; ok {
		close(stop)
		delete(s.typing, key)
	}
	if !on {
		s.typingMu.Unlock()
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		_ = s.Client.SendChatPresence(ctx, to, types.ChatPresencePaused, types.ChatPresenceMediaText)
		return
	}
	stop := make(chan struct{})
	s.typing[key] = stop
	s.typingMu.Unlock()

	send := func(state types.ChatPresence) {
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if err := s.Client.SendChatPresence(ctx, to, state, types.ChatPresenceMediaText); err != nil {
			log.Printf("typing %s: %v", key, err)
		}
	}
	send(types.ChatPresenceComposing)
	go func() {
		tick := time.NewTicker(8 * time.Second)
		defer tick.Stop()
		deadline := time.After(ttl)
		for {
			select {
			case <-stop:
				return
			case <-deadline:
				s.typingMu.Lock()
				if cur, ok := s.typing[key]; ok && cur == stop {
					delete(s.typing, key)
				}
				s.typingMu.Unlock()
				send(types.ChatPresencePaused)
				return
			case <-tick.C:
				send(types.ChatPresenceComposing)
			}
		}
	}()
}

func (g *Gateway) handleTyping(w http.ResponseWriter, r *http.Request, id string) {
	s := g.get(id)
	if s == nil || s.Client == nil || !s.Client.IsConnected() {
		writeJSON(w, http.StatusConflict, map[string]any{"error": "session not connected"})
		return
	}
	var body struct {
		To  string `json:"to"`
		On  *bool  `json:"on"`
		TTL int    `json:"ttl_seconds"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "bad json"})
		return
	}
	to, err := parseRecipient(body.To)
	if err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": err.Error()})
		return
	}
	on := body.On == nil || *body.On
	ttl := time.Duration(body.TTL) * time.Second
	if ttl <= 0 || ttl > 2*time.Minute {
		ttl = 60 * time.Second
	}
	g.setTyping(s, to, on, ttl)
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

// ── receiving ────────────────────────────────────────────────────────────────
func (g *Gateway) attach(s *Session) {
	s.Client.AddEventHandler(func(evt any) {
		switch v := evt.(type) {
		case *events.Message:
			g.onMessage(s, v)
		case *events.Connected:
			g.persistJID(s.ID, s.Client)
			g.notify(map[string]any{"instance": s.ID, "status": "Connected",
				"phone_number": jidUser(s.Client)})
		case *events.Disconnected:
			g.notify(map[string]any{"instance": s.ID, "status": "Disconnected"})
		case *events.LoggedOut:
			_, _ = g.db.Exec(`DELETE FROM instance_map WHERE instance = ?`, s.ID)
			g.notify(map[string]any{"instance": s.ID, "status": "Disconnected"})
		}
	})
}

// phoneOf returns a real phone number for an address that may arrive as a LID.
// WhatsApp increasingly addresses contacts by an internal "linked id"
// (<digits>@lid) instead of their number, and a LID is NOT dialable — sending to
// one, or storing it as a contact's phone, silently breaks replies. The paired
// device keeps a LID<->phone map, so consult it (and the event's own alternative
// address) before falling back to the raw id.
func phoneOf(c *whatsmeow.Client, jid, alt types.JID) string {
	if jid.Server == types.DefaultUserServer {
		return jid.User
	}
	if alt.Server == types.DefaultUserServer && alt.User != "" {
		return alt.User
	}
	if c != nil && c.Store != nil {
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if pn, err := c.Store.GetAltJID(ctx, jid); err == nil &&
			pn.Server == types.DefaultUserServer && pn.User != "" {
			return pn.User
		}
	}
	return jid.User
}

func (g *Gateway) onMessage(s *Session, evt *events.Message) {
	instance := s.ID
	if evt.Info.IsFromMe {
		return // our own echoes are already logged by the send path
	}
	// Status updates, channels and broadcast lists are NOT conversations. A
	// contact posting a status delivers a message to us from their number, so
	// treating it as a chat replies to someone who never wrote to us — which is
	// exactly what happened: eight unsolicited messages to six contacts. Only
	// real one-to-one chats and groups go any further.
	if evt.Info.Chat.Server == types.BroadcastServer ||
		evt.Info.Chat.Server == types.NewsletterServer ||
		evt.Info.Sender.Server == types.NewsletterServer {
		return
	}
	text := evt.Message.GetConversation()
	if text == "" && evt.Message.GetExtendedTextMessage() != nil {
		text = evt.Message.GetExtendedTextMessage().GetText()
	}
	kind := "text"
	var mime, fileName string
	var audio *waE2E.AudioMessage
	switch {
	case evt.Message.GetImageMessage() != nil:
		kind, mime = "image", evt.Message.GetImageMessage().GetMimetype()
		if text == "" {
			text = evt.Message.GetImageMessage().GetCaption()
		}
	case evt.Message.GetDocumentMessage() != nil:
		kind = "document"
		mime = evt.Message.GetDocumentMessage().GetMimetype()
		fileName = evt.Message.GetDocumentMessage().GetFileName()
	case evt.Message.GetAudioMessage() != nil:
		kind, mime = "audio", evt.Message.GetAudioMessage().GetMimetype()
		audio = evt.Message.GetAudioMessage()
	case evt.Message.GetVideoMessage() != nil:
		kind, mime = "video", evt.Message.GetVideoMessage().GetMimetype()
	}

	// Voice notes are fetched here because only the paired device holds the
	// decryption keys — Frappe cannot download them itself. Base64 over the
	// existing POST keeps the node and Frappe independently deployable; voice
	// notes are small, and anything larger is skipped rather than buffered.
	var media string
	if audio != nil {
		if sz := audio.GetFileLength(); sz > 0 && sz <= maxVoiceBytes {
			ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
			data, err := s.Client.Download(ctx, audio)
			cancel()
			if err != nil {
				log.Printf("download voice %s: %v", evt.Info.ID, err)
			} else {
				media = base64.StdEncoding.EncodeToString(data)
			}
		} else {
			log.Printf("voice %s skipped: %d bytes", evt.Info.ID, sz)
		}
	}

	g.post(g.incomingPath, map[string]any{
		"media_b64": media,
		"seconds":   audio.GetSeconds(),
		"instance":  instance,
		"id":        evt.Info.ID,
		"from":      phoneOf(s.Client, evt.Info.Sender, evt.Info.SenderAlt),
		"to":        phoneOf(s.Client, evt.Info.Chat, evt.Info.RecipientAlt),
		"lid":       evt.Info.Sender.String(),
		"type":      kind,
		"text":      text,
		"mime":      mime,
		"file_name": fileName,
		"timestamp": evt.Info.Timestamp.Unix(),
		"push_name": evt.Info.PushName,
		"is_group":  evt.Info.IsGroup,
		"group_subject": func() string {
			if evt.Info.IsGroup {
				return evt.Info.Chat.String()
			}
			return ""
		}(),
	})
}

// ── talking back to Frappe ───────────────────────────────────────────────────
func (g *Gateway) notify(payload map[string]any) {
	g.post(g.eventPath, payload)
}

func (g *Gateway) post(path string, payload map[string]any) {
	body, err := json.Marshal(payload)
	if err != nil {
		return
	}
	req, err := http.NewRequest("POST", g.frappeURL+path, bytes.NewReader(body))
	if err != nil {
		return
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Node-Secret", g.nodeSecret)
	client := &http.Client{Timeout: 30 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		log.Printf("post %s: %v", path, err)
		return
	}
	defer resp.Body.Close()
	if resp.StatusCode >= 400 {
		buf := new(bytes.Buffer)
		_, _ = buf.ReadFrom(resp.Body)
		log.Printf("post %s: HTTP %d %s", path, resp.StatusCode, truncate(buf.String(), 200))
	}
}

func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n]
}
