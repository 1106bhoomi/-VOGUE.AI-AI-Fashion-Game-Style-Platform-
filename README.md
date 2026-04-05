# NEXUS — Unified Social Media Platform

> One login. Every platform. Real-time everything.

A production-grade full-stack social media ecosystem combining Instagram, YouTube, Twitter/X, WhatsApp, Snapchat, and more — built for technical interviews, placements, and portfolio showcases.

---

## 🏗️ Architecture

```
nexus/
├── app.py              # Main Flask app + Socket.IO events + all API routes
├── templates/
│   ├── landing.html    # Marketing landing page + auth modal
│   └── app.html        # Unified app shell (all platforms, one page)
├── static/
│   ├── css/            # (styles inlined for simplicity)
│   └── uploads/        # User uploaded media
├── seed.py             # Demo data seeder
├── requirements.txt
├── Procfile            # Gunicorn/Render config
└── .env.example
```

---

## ⚡ Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Flask 3.x + Blueprints-ready structure |
| Real-time | Flask-SocketIO (eventlet async) |
| Database | SQLite (WAL mode, indexed queries) |
| Frontend | Vanilla JS + CSS Variables (no framework needed) |
| Auth | Session-based + SHA-256 hashing |
| Deployment | Render / Railway (backend) |

---

## 🚀 Local Setup

```bash
# 1. Clone / unzip
cd nexus

# 2. Create virtualenv
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Initialize DB + seed demo data
python seed.py

# 5. Run
python app.py
# → http://localhost:5000
```

**Demo accounts** (after seeding):
- `alice / pass123` — designer
- `bob / pass123` — engineer  
- `carol / pass123` — photographer
- `dave / pass123` — ML researcher
- `eve / pass123` — content creator

---

## 🌐 Deploy to Render (Free)

1. Push to GitHub
2. Create new **Web Service** on [render.com](https://render.com)
3. Set:
   - **Build Command**: `pip install -r requirements.txt && python seed.py`
   - **Start Command**: `gunicorn --worker-class eventlet -w 1 app:app`
4. Add env vars:
   ```
   SECRET_KEY=your-random-secret-here
   PORT=10000
   ```
5. Deploy → Done!

---

## 📡 API Reference

### Auth
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/register` | Register new user |
| POST | `/api/login` | Login |
| POST | `/api/logout` | Logout |
| GET | `/api/me` | Current user info |

### Social
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/instagram/feed` | Personalized feed (paginated) |
| POST | `/api/instagram/post` | Create post |
| GET | `/api/youtube/videos` | Trending videos |
| POST | `/api/youtube/upload` | Upload video |
| GET | `/api/twitter/feed` | Tweet feed |
| POST | `/api/twitter/tweet` | Post tweet |
| GET | `/api/twitter/trending` | Trending hashtags (cached) |

### Users
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/users/search?q=` | Search users |
| GET | `/api/profile/<uid>` | User profile |
| POST | `/api/follow/<uid>` | Follow/unfollow toggle |
| GET | `/api/suggestions` | Suggested users |
| POST | `/api/profile/update` | Update bio/settings |

### Chat
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/chat/list` | All conversations |
| POST | `/api/chat/start` | Start 1:1 chat |
| GET | `/api/chat/<id>/messages` | Get messages |

### Content
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/like` | Toggle like |
| POST | `/api/comment` | Add comment |
| GET | `/api/comments/<type>/<id>` | Get comments |
| GET | `/api/notifications` | Get notifications |
| GET | `/api/admin/stats` | Analytics stats |

---

## 🔌 Socket.IO Events

### Client → Server
| Event | Payload | Description |
|-------|---------|-------------|
| `join_room` | `{room}` | Join any room |
| `leave_room` | `{room}` | Leave room |
| `join_platform` | `{platform}` | Subscribe to platform feed |
| `send_message` | `{chat_id, content, ephemeral}` | Send chat message |
| `typing` | `{chat_id}` | Typing indicator start |
| `stop_typing` | `{chat_id}` | Typing indicator stop |

### Server → Client
| Event | Payload | Description |
|-------|---------|-------------|
| `new_message` | Message object | New chat message |
| `new_post` | Post object | New Instagram post |
| `new_tweet` | Tweet object | New tweet |
| `new_video` | Video object | New video upload |
| `notification` | Notification object | Real-time notification |
| `like_update` | `{content_type, content_id, delta}` | Live like count |
| `user_online` | `{user_id}` | User came online |
| `user_offline` | `{user_id}` | User went offline |
| `user_typing` | `{username, chat_id}` | Someone typing |
| `new_comment` | Comment object | Live comment |

---

## 🧠 Algorithms & System Design

### Personalized Feed
```python
# Instagram: followed users + own posts, sorted by time
SELECT p.* FROM posts p
WHERE p.user_id IN (SELECT following_id FROM followers WHERE follower_id=?)
ORDER BY p.created_at DESC

# YouTube: weighted by engagement
ORDER BY (v.views * 0.3 + v.likes * 0.7) DESC

# Reddit-style ranking
score = (likes + 1) / (age_hours ** 1.5)
```

### Trending Cache
```python
# In-memory cache with 60s TTL
if time.time() - trending_cache['updated'] > 60:
    # Refresh from DB
    trending_cache['data'] = db.execute(...)
    trending_cache['updated'] = time.time()
```

### Notification Engine
- Stored in DB (persistent)
- Real-time via Socket.IO rooms (`user_{id}`)
- Types: follow, like, comment, message
- Unread count badge updates live

---

## 🎯 Features for Interview Talking Points

- **Event-driven architecture**: Socket.IO rooms per user, per platform, per chat
- **Database design**: 11 tables, proper foreign keys, composite indexes
- **Caching**: In-memory trending cache with TTL (Redis-ready pattern)
- **Algorithm**: Reddit-style time-decay ranking for posts
- **Ephemeral messaging**: Auto-expiring messages with client-side countdown
- **Real-time presence**: Online/offline tracking with socket events
- **Multi-tab sync**: Socket events propagate to all connected clients
- **Infinite scroll**: Cursor/offset pagination on all feeds
- **Security**: Session auth, SQL injection prevention via parameterized queries

---

## 📊 Database Schema

```sql
users         — id, username, password(hashed), bio, avatar, dark_mode
followers     — follower_id, following_id (composite PK)
posts         — id, user_id, content, image_url, platform, likes
videos        — id, user_id, title, video_url, thumbnail, views, likes
tweets        — id, user_id, content, hashtags(JSON), likes, parent_id
messages      — id, chat_id, sender_id, content, ephemeral, expires_at
chats         — id, name, is_group, members(JSON), created_by
comments      — id, user_id, content_type, content_id, text
likes         — user_id, content_type, content_id (composite PK)
notifications — id, user_id, type, from_user_id, content, read
stories       — id, user_id, image_url, content, expires_at
hashtags      — id, tag(unique), count, last_used
```

---

## 🎨 Design System

- **Theme**: Dark-first with light mode toggle (CSS variables)
- **Typography**: Syne (display) + DM Sans (body)
- **Palette**: `#0a0a0f` bg, `#ff3b3b` accent, `#3bffa0` success, `#3b8fff` info
- **Components**: Cards, compose boxes, story rings, chat bubbles, toast notifications
- **Animations**: Fade-in, shimmer skeleton loading, message entrance, toast slide

---

Built with ❤️ for showcasing full-stack mastery.
