CREATE TABLE IF NOT EXISTS received_mentions (
    id TEXT UNIQUE PRIMARY KEY,
    author_id TEXT,
    text TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sent_mentions (
    id TEXT UNIQUE PRIMARY KEY,
    replied_to TEXT UNIQUE,
    message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);