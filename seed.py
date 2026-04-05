"""
seed.py — Populate Nexus with demo data for showcasing
Run: python seed.py
"""
import sqlite3, hashlib, json
from datetime import datetime, timedelta
import random

DB = 'nexus.db'

def hash_pw(pw): return hashlib.sha256(pw.encode()).hexdigest()

USERS = [
    ('alice', 'pass123', 'Product designer & creative 🎨'),
    ('bob', 'pass123', 'Full-stack engineer • Open source 💻'),
    ('carol', 'pass123', 'Travel photographer 📸 | 50 countries'),
    ('dave', 'pass123', 'ML researcher @ Nexus AI 🤖'),
    ('eve', 'pass123', 'Content creator & storyteller ✍️'),
]

POSTS = [
    ('Exploring the mountains today — nature hits different at 3000m 🏔️', 'https://images.unsplash.com/photo-1464822759023-fed622ff2c3b?w=800'),
    ('Just shipped a new feature! Clean architecture pays off 🚀', ''),
    ('Golden hour is undefeated 🌅', 'https://images.unsplash.com/photo-1506905925346-21bda4d32df4?w=800'),
    ('Deep learning loss curves going brrr 📉', ''),
    ('Morning coffee and good vibes ☕', 'https://images.unsplash.com/photo-1495474472287-4d71bcdd2085?w=800'),
    ('Street photography dump from Tokyo 🇯🇵', 'https://images.unsplash.com/photo-1540959733332-eab4deabeeaf?w=800'),
    ('Late night debugging session — worth it 💡', ''),
    ('Sunset from the rooftop 🌆', 'https://images.unsplash.com/photo-1477959858617-67f85cf4f1df?w=800'),
]

TWEETS = [
    ('Real talk: the best code is no code at all #engineering #dev', ['engineering', 'dev']),
    ('Just finished a 10km run. Endorphins are real 🏃 #fitness', ['fitness']),
    ('Hot take: async/await ruined my ability to think linearly #javascript #webdev', ['javascript', 'webdev']),
    ('The best camera is the one you have with you #photography #mobile', ['photography', 'mobile']),
    ('New blog post: Building real-time systems with Socket.IO 🔌 #webdev #socketio', ['webdev', 'socketio']),
    ('Consistency > intensity. Every single time. #mindset #growth', ['mindset', 'growth']),
    ('AI is not replacing developers, it is amplifying them #AI #coding', ['AI', 'coding']),
    ('What is everyone working on this weekend? Drop it below 👇 #buildinpublic', ['buildinpublic']),
    ('Shipped to prod on Friday. Living on the edge 😅 #devlife', ['devlife']),
    ('Sleep is the ultimate performance optimizer #health #productivity', ['health', 'productivity']),
]

VIDEOS = [
    ('Building a Real-Time Chat App with Socket.IO', 'Complete guide to WebSocket magic', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'https://images.unsplash.com/photo-1461749280684-dccba630e2f6?w=480'),
    ('Python Flask in 60 Minutes', 'Everything you need to get started', '', 'https://images.unsplash.com/photo-1555949963-aa79dcee981c?w=480'),
    ('The Future of AI in 2024', 'Deep dive into trends', '', 'https://images.unsplash.com/photo-1677442136019-21780ecad995?w=480'),
    ('Street Photography Masterclass', 'Capturing life in the city', '', 'https://images.unsplash.com/photo-1492691527719-9d1e07e534b4?w=480'),
    ('Minimal Desk Setup Tour', 'Clean workspace = clean mind', '', 'https://images.unsplash.com/photo-1593642632559-0c6d3fc62b89?w=480'),
    ('React vs Vue vs Svelte 2024', 'Which should you learn?', '', 'https://images.unsplash.com/photo-1633356122544-f134324a6cee?w=480'),
]

def seed():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    
    # Users
    user_ids = []
    for username, pw, bio in USERS:
        try:
            cur = conn.execute("INSERT INTO users (username,password,bio) VALUES (?,?,?)", 
                               (username, hash_pw(pw), bio))
            user_ids.append(cur.lastrowid)
            print(f"  Created user: {username}")
        except:
            user = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
            if user: user_ids.append(user['id'])
    
    if not user_ids:
        print("No users created — may already be seeded")
        conn.close()
        return
    
    # Follows
    for i, uid in enumerate(user_ids):
        for j, tid in enumerate(user_ids):
            if i != j and random.random() > 0.4:
                conn.execute("INSERT OR IGNORE INTO followers (follower_id,following_id) VALUES (?,?)", (uid,tid))
    
    # Posts
    for i, (content, img) in enumerate(POSTS):
        uid = user_ids[i % len(user_ids)]
        ago = timedelta(hours=random.randint(1, 72))
        ts = (datetime.now() - ago).isoformat()
        conn.execute("INSERT INTO posts (user_id,content,image_url,platform,likes,created_at) VALUES (?,?,?,?,?,?)",
                     (uid, content, img, 'instagram', random.randint(10, 500), ts))
    
    # Tweets
    for content, tags in TWEETS:
        uid = random.choice(user_ids)
        ago = timedelta(hours=random.randint(1, 48))
        ts = (datetime.now() - ago).isoformat()
        conn.execute("INSERT INTO tweets (user_id,content,hashtags,likes,created_at) VALUES (?,?,?,?,?)",
                     (uid, content, json.dumps(tags), random.randint(0, 200), ts))
        for tag in tags:
            conn.execute("INSERT INTO hashtags (tag,count) VALUES (?,?) ON CONFLICT(tag) DO UPDATE SET count=count+?",
                         (tag, random.randint(5,50), random.randint(5,50)))
    
    # Videos
    for title, desc, url, thumb in VIDEOS:
        uid = random.choice(user_ids)
        ago = timedelta(hours=random.randint(2, 168))
        ts = (datetime.now() - ago).isoformat()
        conn.execute("INSERT INTO videos (user_id,title,description,video_url,thumbnail,views,likes,created_at) VALUES (?,?,?,?,?,?,?,?)",
                     (uid, title, desc, url, thumb, random.randint(100,50000), random.randint(10,2000), ts))
    
    # Stories (fresh)
    for uid in user_ids[:3]:
        expires = (datetime.now() + timedelta(hours=20)).isoformat()
        conn.execute("INSERT INTO stories (user_id,content,expires_at) VALUES (?,?,?)",
                     (uid, '🌟 Today\'s story', expires))
    
    # DM chats
    for i in range(min(3, len(user_ids)-1)):
        members = sorted([user_ids[0], user_ids[i+1]])
        chat_id = f"dm_{members[0]}_{members[1]}"
        conn.execute("INSERT OR IGNORE INTO chats (id,members) VALUES (?,?)", 
                     (chat_id, json.dumps(members)))
        # Seed messages
        for j in range(3):
            sender = members[j%2]
            msgs = ['Hey! Welcome to Nexus 👋', 'This platform is amazing!', 'Let\'s connect 🚀']
            ago = timedelta(minutes=random.randint(5,120))
            ts = (datetime.now() - ago).isoformat()
            conn.execute("INSERT INTO messages (chat_id,sender_id,content,created_at) VALUES (?,?,?,?)",
                         (chat_id, sender, msgs[j], ts))
    
    conn.commit()
    conn.close()
    print("\n✅ Demo data seeded successfully!")
    print("\nDemo accounts:")
    for username, pw, _ in USERS:
        print(f"  Username: {username} | Password: {pw}")

if __name__ == '__main__':
    # Init DB first
    import sys; sys.path.insert(0, '.')
    from app import init_db
    init_db()
    print("Seeding demo data...")
    seed()
