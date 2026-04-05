from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from flask_socketio import SocketIO, emit, join_room, leave_room
from datetime import datetime, timedelta
import sqlite3, hashlib, json, time, os, re
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'nexus-secret-2024-ultra')
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

DB_PATH = os.environ.get('DB_PATH', 'nexus.db')
online_users = {}  # user_id -> {sid, last_seen}
trending_cache = {'data': [], 'updated': 0}

# ─── DB HELPERS ────────────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            bio TEXT DEFAULT '',
            avatar TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            dark_mode INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS followers (
            follower_id INTEGER, following_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(follower_id, following_id),
            FOREIGN KEY(follower_id) REFERENCES users(id),
            FOREIGN KEY(following_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            content TEXT,
            image_url TEXT,
            platform TEXT DEFAULT 'instagram',
            likes INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            video_url TEXT,
            thumbnail TEXT,
            views INTEGER DEFAULT 0,
            likes INTEGER DEFAULT 0,
            dislikes INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS tweets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            hashtags TEXT,
            likes INTEGER DEFAULT 0,
            retweets INTEGER DEFAULT 0,
            parent_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            sender_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            msg_type TEXT DEFAULT 'text',
            seen INTEGER DEFAULT 0,
            ephemeral INTEGER DEFAULT 0,
            expires_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(sender_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY,
            name TEXT,
            is_group INTEGER DEFAULT 0,
            members TEXT NOT NULL,
            created_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            content_type TEXT NOT NULL,
            content_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS likes (
            user_id INTEGER, content_type TEXT, content_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id, content_type, content_id)
        );
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            from_user_id INTEGER,
            content TEXT,
            read INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS stories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            image_url TEXT,
            content TEXT,
            expires_at TIMESTAMP NOT NULL,
            views INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS hashtags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tag TEXT UNIQUE NOT NULL,
            count INTEGER DEFAULT 0,
            last_used TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id);
        CREATE INDEX IF NOT EXISTS idx_posts_platform ON posts(platform);
        CREATE INDEX IF NOT EXISTS idx_tweets_user ON tweets(user_id);
        CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id);
        CREATE INDEX IF NOT EXISTS idx_notifs_user ON notifications(user_id);
        CREATE INDEX IF NOT EXISTS idx_followers ON followers(follower_id, following_id);
        """)

# ─── AUTH HELPERS ───────────────────────────────────────────────────────────────
def hash_pw(pw): return hashlib.sha256(pw.encode()).hexdigest()

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'unauthorized'}), 401
        return f(*args, **kwargs)
    return decorated

def get_current_user():
    if 'user_id' not in session: return None
    with get_db() as db:
        return db.execute("SELECT * FROM users WHERE id=?", (session['user_id'],)).fetchone()

# ─── NOTIFICATION ENGINE ─────────────────────────────────────────────────────────
def send_notification(user_id, ntype, from_user_id=None, content=''):
    with get_db() as db:
        db.execute("INSERT INTO notifications (user_id,type,from_user_id,content) VALUES (?,?,?,?)",
                   (user_id, ntype, from_user_id, content))
    # Real-time push
    socketio.emit('notification', {
        'type': ntype, 'from_user_id': from_user_id, 'content': content,
        'time': datetime.now().isoformat()
    }, room=f'user_{user_id}')

# ─── RANKING ALGORITHM ────────────────────────────────────────────────────────────
def reddit_score(likes, created_at_str):
    try:
        created = datetime.fromisoformat(created_at_str)
        age_hours = max((datetime.now() - created).total_seconds() / 3600, 1)
        return (likes + 1) / (age_hours ** 1.5)
    except: return 0

# ─── ROUTES: AUTH ──────────────────────────────────────────────────────────────
@app.route('/')
def index():
    if 'user_id' in session: return redirect('/app')
    return render_template('landing.html')

@app.route('/api/register', methods=['POST'])
def register():
    d = request.json
    username = d.get('username','').strip()
    password = d.get('password','')
    if not username or not password: return jsonify({'error':'Required'}), 400
    with get_db() as db:
        try:
            db.execute("INSERT INTO users (username,password) VALUES (?,?)", (username, hash_pw(password)))
            user = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            session['user_id'] = user['id']
            session['username'] = user['username']
            return jsonify({'ok': True, 'user': {'id': user['id'], 'username': user['username']}})
        except: return jsonify({'error':'Username taken'}), 409

@app.route('/api/login', methods=['POST'])
def login():
    d = request.json
    with get_db() as db:
        user = db.execute("SELECT * FROM users WHERE username=? AND password=?",
                          (d.get('username',''), hash_pw(d.get('password','')))).fetchone()
    if not user: return jsonify({'error':'Invalid credentials'}), 401
    session['user_id'] = user['id']
    session['username'] = user['username']
    return jsonify({'ok': True, 'user': dict(user)})

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'ok': True})

@app.route('/app')
def main_app():
    if 'user_id' not in session: return redirect('/')
    return render_template('app.html')

# ─── ROUTES: USER ──────────────────────────────────────────────────────────────
@app.route('/api/me')
@login_required
def me():
    with get_db() as db:
        user = db.execute("SELECT id,username,bio,avatar,created_at,dark_mode FROM users WHERE id=?",
                          (session['user_id'],)).fetchone()
        fc = db.execute("SELECT COUNT(*) as c FROM followers WHERE follower_id=?", (session['user_id'],)).fetchone()['c']
        fg = db.execute("SELECT COUNT(*) as c FROM followers WHERE following_id=?", (session['user_id'],)).fetchone()['c']
        unread = db.execute("SELECT COUNT(*) as c FROM notifications WHERE user_id=? AND read=0",
                            (session['user_id'],)).fetchone()['c']
    return jsonify({**dict(user), 'following_count': fc, 'followers_count': fg, 'unread_notifs': unread,
                    'online': True})

@app.route('/api/users/search')
@login_required
def search_users():
    q = request.args.get('q','').strip()
    if not q: return jsonify([])
    with get_db() as db:
        users = db.execute(
            "SELECT id,username,bio,avatar FROM users WHERE username LIKE ? LIMIT 10",
            (f'%{q}%',)).fetchall()
        result = []
        for u in users:
            followed = db.execute("SELECT 1 FROM followers WHERE follower_id=? AND following_id=?",
                                  (session['user_id'], u['id'])).fetchone()
            result.append({**dict(u), 'is_following': bool(followed)})
    return jsonify(result)

@app.route('/api/profile/<int:uid>')
@login_required
def profile(uid):
    with get_db() as db:
        user = db.execute("SELECT id,username,bio,avatar,created_at FROM users WHERE id=?", (uid,)).fetchone()
        if not user: return jsonify({'error':'Not found'}), 404
        fc = db.execute("SELECT COUNT(*) as c FROM followers WHERE follower_id=?", (uid,)).fetchone()['c']
        fg = db.execute("SELECT COUNT(*) as c FROM followers WHERE following_id=?", (uid,)).fetchone()['c']
        posts = db.execute("SELECT * FROM posts WHERE user_id=? ORDER BY created_at DESC LIMIT 12", (uid,)).fetchall()
        is_following = db.execute("SELECT 1 FROM followers WHERE follower_id=? AND following_id=?",
                                  (session['user_id'], uid)).fetchone()
    return jsonify({**dict(user), 'following_count': fc, 'followers_count': fg,
                    'posts': [dict(p) for p in posts], 'is_following': bool(is_following)})

@app.route('/api/follow/<int:uid>', methods=['POST'])
@login_required
def follow(uid):
    me = session['user_id']
    if uid == me: return jsonify({'error':'Cannot follow self'}), 400
    with get_db() as db:
        existing = db.execute("SELECT 1 FROM followers WHERE follower_id=? AND following_id=?", (me, uid)).fetchone()
        if existing:
            db.execute("DELETE FROM followers WHERE follower_id=? AND following_id=?", (me, uid))
            action = 'unfollowed'
        else:
            db.execute("INSERT INTO followers (follower_id,following_id) VALUES (?,?)", (me, uid))
            action = 'followed'
            send_notification(uid, 'follow', me, f'{session["username"]} followed you')
    return jsonify({'action': action})

@app.route('/api/profile/update', methods=['POST'])
@login_required
def update_profile():
    d = request.json
    with get_db() as db:
        if 'bio' in d: db.execute("UPDATE users SET bio=? WHERE id=?", (d['bio'], session['user_id']))
        if 'dark_mode' in d: db.execute("UPDATE users SET dark_mode=? WHERE id=?", (d['dark_mode'], session['user_id']))
    return jsonify({'ok': True})

@app.route('/api/suggestions')
@login_required
def suggestions():
    me = session['user_id']
    with get_db() as db:
        users = db.execute("""
            SELECT u.id,u.username,u.bio,u.avatar,
                   (SELECT COUNT(*) FROM followers WHERE following_id=u.id) as followers_count
            FROM users u
            WHERE u.id != ?
              AND u.id NOT IN (SELECT following_id FROM followers WHERE follower_id=?)
            ORDER BY followers_count DESC LIMIT 5
        """, (me, me)).fetchall()
    return jsonify([dict(u) for u in users])

# ─── ROUTES: INSTAGRAM ──────────────────────────────────────────────────────────
@app.route('/api/instagram/feed')
@login_required
def insta_feed():
    me = session['user_id']
    page = int(request.args.get('page', 1))
    offset = (page - 1) * 10
    with get_db() as db:
        posts = db.execute("""
            SELECT p.*, u.username, u.avatar,
                   (SELECT COUNT(*) FROM comments WHERE content_type='post' AND content_id=p.id) as comment_count,
                   (SELECT 1 FROM likes WHERE user_id=? AND content_type='post' AND content_id=p.id) as is_liked
            FROM posts p JOIN users u ON p.user_id=u.id
            WHERE p.platform='instagram'
              AND (p.user_id=? OR p.user_id IN (SELECT following_id FROM followers WHERE follower_id=?))
            ORDER BY p.created_at DESC LIMIT 10 OFFSET ?
        """, (me, me, me, offset)).fetchall()
    return jsonify([dict(p) for p in posts])

@app.route('/api/instagram/post', methods=['POST'])
@login_required
def insta_post():
    d = request.json
    with get_db() as db:
        cur = db.execute("INSERT INTO posts (user_id,content,image_url,platform) VALUES (?,?,?,?)",
                         (session['user_id'], d.get('content',''), d.get('image_url',''), 'instagram'))
        post_id = cur.lastrowid
        post = db.execute("""SELECT p.*,u.username,u.avatar FROM posts p JOIN users u ON p.user_id=u.id
                             WHERE p.id=?""", (post_id,)).fetchone()
    socketio.emit('new_post', dict(post), room='instagram')
    return jsonify(dict(post))

@app.route('/api/stories')
@login_required
def get_stories():
    me = session['user_id']
    with get_db() as db:
        stories = db.execute("""
            SELECT s.*, u.username, u.avatar FROM stories s JOIN users u ON s.user_id=u.id
            WHERE s.expires_at > ? AND (s.user_id=? OR s.user_id IN 
                  (SELECT following_id FROM followers WHERE follower_id=?))
            ORDER BY s.created_at DESC
        """, (datetime.now().isoformat(), me, me)).fetchall()
    return jsonify([dict(s) for s in stories])

@app.route('/api/stories', methods=['POST'])
@login_required
def add_story():
    d = request.json
    expires = (datetime.now() + timedelta(hours=24)).isoformat()
    with get_db() as db:
        db.execute("INSERT INTO stories (user_id,image_url,content,expires_at) VALUES (?,?,?,?)",
                   (session['user_id'], d.get('image_url',''), d.get('content',''), expires))
    return jsonify({'ok': True})

# ─── ROUTES: YOUTUBE ────────────────────────────────────────────────────────────
@app.route('/api/youtube/videos')
@login_required
def yt_videos():
    page = int(request.args.get('page', 1))
    offset = (page-1)*12
    me = session['user_id']
    with get_db() as db:
        videos = db.execute("""
            SELECT v.*, u.username, u.avatar,
                   (SELECT COUNT(*) FROM comments WHERE content_type='video' AND content_id=v.id) as comment_count,
                   (SELECT 1 FROM likes WHERE user_id=? AND content_type='video' AND content_id=v.id) as is_liked
            FROM videos v JOIN users u ON v.user_id=u.id
            ORDER BY (v.views * 0.3 + v.likes * 0.7) DESC LIMIT 12 OFFSET ?
        """, (me, offset)).fetchall()
    return jsonify([dict(v) for v in videos])

@app.route('/api/youtube/upload', methods=['POST'])
@login_required
def yt_upload():
    d = request.json
    with get_db() as db:
        cur = db.execute("INSERT INTO videos (user_id,title,description,video_url,thumbnail) VALUES (?,?,?,?,?)",
                         (session['user_id'], d['title'], d.get('description',''),
                          d.get('video_url',''), d.get('thumbnail','')))
        vid = db.execute("SELECT v.*,u.username FROM videos v JOIN users u ON v.user_id=u.id WHERE v.id=?",
                         (cur.lastrowid,)).fetchone()
    socketio.emit('new_video', dict(vid), room='youtube')
    return jsonify(dict(vid))

@app.route('/api/youtube/view/<int:vid>', methods=['POST'])
@login_required
def yt_view(vid):
    with get_db() as db:
        db.execute("UPDATE videos SET views=views+1 WHERE id=?", (vid,))
    return jsonify({'ok': True})

# ─── ROUTES: TWITTER ────────────────────────────────────────────────────────────
def extract_hashtags(text):
    return list(set(re.findall(r'#(\w+)', text.lower())))

@app.route('/api/twitter/feed')
@login_required
def twitter_feed():
    me = session['user_id']
    page = int(request.args.get('page', 1))
    offset = (page-1)*15
    with get_db() as db:
        tweets = db.execute("""
            SELECT t.*, u.username, u.avatar,
                   (SELECT COUNT(*) FROM tweets WHERE parent_id=t.id) as reply_count,
                   (SELECT 1 FROM likes WHERE user_id=? AND content_type='tweet' AND content_id=t.id) as is_liked
            FROM tweets t JOIN users u ON t.user_id=u.id
            WHERE t.parent_id IS NULL
            ORDER BY t.created_at DESC LIMIT 15 OFFSET ?
        """, (me, offset)).fetchall()
    return jsonify([dict(t) for t in tweets])

@app.route('/api/twitter/tweet', methods=['POST'])
@login_required
def post_tweet():
    d = request.json
    content = d.get('content','').strip()[:280]
    if not content: return jsonify({'error':'Empty'}), 400
    tags = extract_hashtags(content)
    with get_db() as db:
        cur = db.execute("INSERT INTO tweets (user_id,content,hashtags,parent_id) VALUES (?,?,?,?)",
                         (session['user_id'], content, json.dumps(tags), d.get('parent_id')))
        for tag in tags:
            db.execute("INSERT INTO hashtags (tag,count) VALUES (?,1) ON CONFLICT(tag) DO UPDATE SET count=count+1, last_used=CURRENT_TIMESTAMP", (tag,))
        tweet = db.execute("""SELECT t.*,u.username,u.avatar FROM tweets t JOIN users u ON t.user_id=u.id WHERE t.id=?""",
                           (cur.lastrowid,)).fetchone()
    socketio.emit('new_tweet', dict(tweet), room='twitter')
    return jsonify(dict(tweet))

@app.route('/api/twitter/trending')
@login_required
def trending():
    now = time.time()
    if now - trending_cache['updated'] > 60:
        with get_db() as db:
            tags = db.execute("""SELECT tag, count FROM hashtags 
                                 WHERE last_used > datetime('now','-24 hours')
                                 ORDER BY count DESC LIMIT 10""").fetchall()
        trending_cache['data'] = [dict(t) for t in tags]
        trending_cache['updated'] = now
    return jsonify(trending_cache['data'])

# ─── ROUTES: CHAT ───────────────────────────────────────────────────────────────
@app.route('/api/chat/list')
@login_required
def chat_list():
    me = str(session['user_id'])
    with get_db() as db:
        chats = db.execute("""SELECT c.*, 
                               (SELECT content FROM messages WHERE chat_id=c.id ORDER BY created_at DESC LIMIT 1) as last_msg,
                               (SELECT created_at FROM messages WHERE chat_id=c.id ORDER BY created_at DESC LIMIT 1) as last_time,
                               (SELECT COUNT(*) FROM messages WHERE chat_id=c.id AND seen=0 AND sender_id!=?) as unread
                               FROM chats c WHERE c.members LIKE ?
                               ORDER BY last_time DESC""",
                           (session['user_id'], f'%{me}%')).fetchall()
    return jsonify([dict(c) for c in chats])

@app.route('/api/chat/start', methods=['POST'])
@login_required
def start_chat():
    d = request.json
    target_id = d.get('user_id')
    me = session['user_id']
    members = sorted([me, target_id])
    chat_id = f"dm_{members[0]}_{members[1]}"
    with get_db() as db:
        db.execute("INSERT OR IGNORE INTO chats (id,members,is_group) VALUES (?,?,0)",
                   (chat_id, json.dumps(members)))
    return jsonify({'chat_id': chat_id})

@app.route('/api/chat/<chat_id>/messages')
@login_required
def get_messages(chat_id):
    limit = int(request.args.get('limit', 50))
    with get_db() as db:
        msgs = db.execute("""SELECT m.*, u.username, u.avatar FROM messages m 
                             JOIN users u ON m.sender_id=u.id
                             WHERE m.chat_id=? AND (m.ephemeral=0 OR m.expires_at > ?)
                             ORDER BY m.created_at DESC LIMIT ?""",
                          (chat_id, datetime.now().isoformat(), limit)).fetchall()
        db.execute("UPDATE messages SET seen=1 WHERE chat_id=? AND sender_id!=?",
                   (chat_id, session['user_id']))
    return jsonify([dict(m) for m in reversed(msgs)])

# ─── ROUTES: LIKES & COMMENTS ──────────────────────────────────────────────────
@app.route('/api/like', methods=['POST'])
@login_required
def toggle_like():
    d = request.json
    me = session['user_id']
    ctype, cid = d['content_type'], d['content_id']
    with get_db() as db:
        existing = db.execute("SELECT 1 FROM likes WHERE user_id=? AND content_type=? AND content_id=?",
                              (me, ctype, cid)).fetchone()
        if existing:
            db.execute("DELETE FROM likes WHERE user_id=? AND content_type=? AND content_id=?", (me, ctype, cid))
            delta = -1
        else:
            db.execute("INSERT INTO likes (user_id,content_type,content_id) VALUES (?,?,?)", (me, ctype, cid))
            delta = 1
        # Update denorm count
        table_map = {'post': 'posts', 'video': 'videos', 'tweet': 'tweets'}
        if ctype in table_map:
            db.execute(f"UPDATE {table_map[ctype]} SET likes=likes+? WHERE id=?", (delta, cid))
    socketio.emit('like_update', {'content_type': ctype, 'content_id': cid, 'delta': delta})
    return jsonify({'liked': delta == 1})

@app.route('/api/comment', methods=['POST'])
@login_required
def add_comment():
    d = request.json
    with get_db() as db:
        cur = db.execute("INSERT INTO comments (user_id,content_type,content_id,text) VALUES (?,?,?,?)",
                         (session['user_id'], d['content_type'], d['content_id'], d['text']))
        comment = db.execute("""SELECT c.*,u.username,u.avatar FROM comments c 
                                JOIN users u ON c.user_id=u.id WHERE c.id=?""",
                             (cur.lastrowid,)).fetchone()
    socketio.emit('new_comment', dict(comment), room=f"{d['content_type']}_{d['content_id']}")
    return jsonify(dict(comment))

@app.route('/api/comments/<content_type>/<int:content_id>')
@login_required
def get_comments(content_type, content_id):
    with get_db() as db:
        comments = db.execute("""SELECT c.*,u.username,u.avatar FROM comments c 
                                 JOIN users u ON c.user_id=u.id 
                                 WHERE c.content_type=? AND c.content_id=?
                                 ORDER BY c.created_at DESC LIMIT 20""",
                              (content_type, content_id)).fetchall()
    return jsonify([dict(c) for c in comments])

# ─── ROUTES: NOTIFICATIONS ──────────────────────────────────────────────────────
@app.route('/api/notifications')
@login_required
def get_notifications():
    with get_db() as db:
        notifs = db.execute("""SELECT n.*,u.username,u.avatar FROM notifications n
                               LEFT JOIN users u ON n.from_user_id=u.id
                               WHERE n.user_id=? ORDER BY n.created_at DESC LIMIT 30""",
                            (session['user_id'],)).fetchall()
        db.execute("UPDATE notifications SET read=1 WHERE user_id=?", (session['user_id'],))
    return jsonify([dict(n) for n in notifs])

# ─── ROUTES: ANALYTICS ─────────────────────────────────────────────────────────
@app.route('/api/admin/stats')
@login_required
def admin_stats():
    with get_db() as db:
        total_users = db.execute("SELECT COUNT(*) as c FROM users").fetchone()['c']
        online_count = len(online_users)
        posts_today = db.execute("SELECT COUNT(*) as c FROM posts WHERE date(created_at)=date('now')").fetchone()['c']
        tweets_today = db.execute("SELECT COUNT(*) as c FROM tweets WHERE date(created_at)=date('now')").fetchone()['c']
        top_users = db.execute("""SELECT u.username, COUNT(p.id) as post_count 
                                  FROM users u LEFT JOIN posts p ON u.id=p.user_id
                                  GROUP BY u.id ORDER BY post_count DESC LIMIT 5""").fetchall()
    return jsonify({'total_users': total_users, 'online_count': online_count,
                    'posts_today': posts_today, 'tweets_today': tweets_today,
                    'top_users': [dict(u) for u in top_users]})

# ─── SOCKET.IO EVENTS ──────────────────────────────────────────────────────────
@socketio.on('connect')
def on_connect():
    if 'user_id' in session:
        uid = session['user_id']
        online_users[uid] = {'sid': request.sid, 'last_seen': time.time()}
        join_room(f'user_{uid}')
        socketio.emit('user_online', {'user_id': uid}, skip_sid=request.sid)

@socketio.on('disconnect')
def on_disconnect():
    if 'user_id' in session:
        uid = session['user_id']
        online_users.pop(uid, None)
        socketio.emit('user_offline', {'user_id': uid})

@socketio.on('join_room')
def on_join_room(data):
    join_room(data['room'])

@socketio.on('leave_room')
def on_leave_room(data):
    leave_room(data['room'])

@socketio.on('send_message')
def on_send_message(data):
    if 'user_id' not in session: return
    me = session['user_id']
    chat_id = data['chat_id']
    content = data.get('content','').strip()
    ephemeral = data.get('ephemeral', False)
    expires = (datetime.now() + timedelta(seconds=30)).isoformat() if ephemeral else None
    if not content: return
    with get_db() as db:
        cur = db.execute("INSERT INTO messages (chat_id,sender_id,content,ephemeral,expires_at) VALUES (?,?,?,?,?)",
                         (chat_id, me, content, 1 if ephemeral else 0, expires))
        msg = db.execute("""SELECT m.*,u.username,u.avatar FROM messages m 
                            JOIN users u ON m.sender_id=u.id WHERE m.id=?""",
                         (cur.lastrowid,)).fetchone()
    emit('new_message', dict(msg), room=chat_id)

@socketio.on('typing')
def on_typing(data):
    emit('user_typing', {'user_id': session.get('user_id'), 'username': session.get('username'),
                         'chat_id': data['chat_id']}, room=data['chat_id'], skip_sid=request.sid)

@socketio.on('stop_typing')
def on_stop_typing(data):
    emit('user_stop_typing', {'chat_id': data['chat_id']}, room=data['chat_id'], skip_sid=request.sid)

@socketio.on('join_platform')
def on_join_platform(data):
    join_room(data['platform'])

if __name__ == '__main__':
    init_db()
    port = int(os.environ.get('PORT', 5000))
    socketio.run(app, host='0.0.0.0', port=port, debug=False)
