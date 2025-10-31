import os
import sys
import dotenv
import asyncio
import threading
from x_api import X
from utils.db import DB
from requests import request
from utils.socket import sio
from utils.parser import getCharacterFromMention

dotenv.load_dotenv()

class Bot:
    def __init__(self) -> None:
        print("[Bot] Initializing bot...")
        self.x = X()
        self.sio = None
        self.ai_namespace = os.getenv("AI_SIO_NAMESPACE", "/")
        self.pending_ai: dict[str, asyncio.Future] = {}
        self._handlers_registered: bool = False

        self.db = DB("db/history.db")
        self.db.init()

        self.queue: list[dict[str, any]] = []

    # Start listening for the mentions
    def start(self) -> None:
        # Get latest mention id from the database
        latest_mention = self.db.fetch_one(
            "SELECT id FROM received_mentions ORDER BY created_at DESC LIMIT 1"
        )
        latest_mention_id: str | None = (
            latest_mention["id"] if latest_mention is not None else None
        )
        print(f"[Bot] Starting... latest_mention_id={latest_mention_id}")

        # Run listener and answer parallelly and join to keep main process alive
        self.listen_thread = threading.Thread(
            target=lambda: asyncio.run(self.listen_loop(latest_mention_id)),
            name="listen_thread",
        )
        self.answer_thread = threading.Thread(
            target=lambda: asyncio.run(self.answer_loop()),
            name="answer_thread",
        )

        self.listen_thread.start()
        self.answer_thread.start()

        # Block main thread until worker threads exit
        self.listen_thread.join()
        self.answer_thread.join()

    async def listen_loop(self, last_mention_id) -> None:
        while True:
            try:
                print(f"[Bot] Polling mentions since_id={last_mention_id}...")
                self.x.listen(last_mention_id, self.addQueue)
                # Update last_mention_id from X after successful poll
                try:
                    if getattr(self.x, "last_mention_id", None):
                        print(f"[Bot] Updating since_id -> {self.x.last_mention_id}")
                        last_mention_id = self.x.last_mention_id
                except Exception as e:
                    print(f"[Bot] Failed to update since_id: {e}")
            except Exception as e:
                print(f"Error in listen_loop: {e}")
            finally:
                print("[Bot] listen_loop sleeping for 5m...")
                await asyncio.sleep(300)

    async def answer_loop(self) -> bool:
        while True:
            # Ensure socket connection once and register handlers
            if self.sio is None:
                try:
                    print("[Bot] Connecting to AI socket...")
                    self.sio = await sio()
                    print("[Bot] AI socket connected.")
                    if not self._handlers_registered:
                        @self.sio.on("rp_twitter_result", namespace=self.ai_namespace)
                        async def _on_rp_twitter_result(data):
                            try:
                                rid = data.get("request_id") if isinstance(data, dict) else None
                                text = data.get("text") if isinstance(data, dict) else None
                                fut = self.pending_ai.pop(str(rid), None)
                                if fut is not None and not fut.done():
                                    fut.set_result(text)
                            except Exception as cb_err:
                                print(f"AI result handler error: {cb_err}")

                        @self.sio.on("rp_error", namespace=self.ai_namespace)
                        async def _on_rp_error(data):
                            try:
                                rid = data.get("request_id") if isinstance(data, dict) else None
                                message = data.get("message") if isinstance(data, dict) else "AI error"
                                fut = self.pending_ai.pop(str(rid), None)
                                if fut is not None and not fut.done():
                                    fut.set_exception(Exception(message))
                            except Exception as cb_err:
                                print(f"AI error handler error: {cb_err}")

                        self._handlers_registered = True
                except Exception as e:
                    print(f"Error connecting to AI socket: {e}")
                    await asyncio.sleep(300)
                    continue
            # No items in the queue, wait a bit before checking again
            if not self.queue or len(self.queue) == 0:
                print("[Bot] Queue empty. Sleeping 5m...")
                await asyncio.sleep(300)
                continue

            mention = self.queue[0]
            print(f"[Bot] Processing mention id={mention.get('id')} ...")

            ## Create an answer to mention
            # Get whole conversation by conversation_id (fallback to id)
            conversation_id = mention.get("conversation_id", mention["id"]) if isinstance(mention, dict) else mention["id"]
            print(f"[Bot] Fetching conversation for conversation_id={conversation_id}")
            conversation = self.x.get_conversation_from_mention(conversation_id)
            if conversation and isinstance(conversation, dict):
                print(f"[Bot] Conversation fetched with {len(conversation.get('data', []))} messages")
            else:
                print("[Bot] No conversation found, will fallback to single mention text")

            # Get character from mention
            character_raw: str | None = getCharacterFromMention(mention["text"])
            print(f"[Bot] Character detected from mention: {character_raw}")

            # Look at conversation history for character name
            if (character_raw is None or not character_raw):
                if (conversation is not None and "data" in conversation and len(conversation["data"]) > 0):
                    for msg in conversation["data"]:
                        character_raw = getCharacterFromMention(msg["text"])
                        if (character_raw is not None and character_raw):
                            print(f"[Bot] Character detected from conversation: {character_raw}")
                            break

            if (character_raw is None or not character_raw):
                print(f"Character '{character_raw}' not found for mention {mention['id']}, skipping...")
                self.queue.pop(0)
                continue

            # Use prevalidated character from enqueue only (no extra fetch here)
            char = mention.get("_char")
            print("[Character]: ", char)

            if not char or not char.get("name"):
                print(f"Character '{character_raw}' not found for mention {mention['id']}, skipping...")
                self.queue.pop(0)
                print(f"[Bot] Removed mention id={mention.get('id')} from queue (character not found)")
                continue

            # Get AI-generated answer
            answer = None

            try:
                # Build previous mentions string
                previous_mentions = ""
                if conversation is not None and isinstance(conversation, dict) and "data" in conversation:
                    try:
                        msgs = conversation["data"]
                        # naive chronological join
                        previous_mentions = "\n".join([m.get("text", "").replace("@elowenbot", "").trim() for m in msgs if isinstance(m, dict)])
                    except Exception:
                        previous_mentions = mention.get("text", "")
                else:
                    previous_mentions = mention.get("text", "")

                rid = str(mention["id"])
                payload = {
                    "character": char,
                    "previous_mentions": previous_mentions,
                    "request_id": rid,
                }
                print(f"[Bot] Emitting 'rp_twitter' for request_id={rid} (prev_mentions_len={len(previous_mentions)})")

                # Prepare a future and emit request
                loop = asyncio.get_running_loop()
                fut: asyncio.Future = loop.create_future()
                self.pending_ai[rid] = fut

                await self.sio.emit("rp_twitter", payload, namespace=self.ai_namespace)
                print(f"[Bot] Awaiting AI response for request_id={rid}...")

                # Wait for response event
                answer = await asyncio.wait_for(fut, timeout=120)
                print(f"[Bot] AI response received for request_id={rid}, answer_len={(len(answer) if isinstance(answer, str) else 'n/a')}")
            except Exception as e:
                print(f"AI generation error for mention {mention['id']}: {e}")
                self.sio = None

            if (answer is None or not answer):
                print(f"Failed to generate answer for mention {mention['id']}, skipping...")
                await asyncio.sleep(300)
                continue

            try:
                print(f"[Bot] Posting reply to mention id={mention.get('id')}...")
                reply_res = self.x.reply(mention, answer)

                # Save latest mention id to the database
                try:
                    # Save sent reply
                    sent_id = None
                    if isinstance(reply_res, dict):
                        # Twitter v2 returns { data: { id, text } }
                        data_obj = reply_res.get("data") if "data" in reply_res else reply_res
                        if isinstance(data_obj, dict):
                            sent_id = data_obj.get("id")

                    self.db.execute_query(
                        "INSERT OR IGNORE INTO sent_mentions (id, replied_to, message) VALUES (?, ?, ?)",
                        (sent_id if sent_id else "", mention["id"], answer),
                    )
                    print(f"[Bot] Saved sent mention id={sent_id} replied_to={mention.get('id')}")
                except Exception as db_err:
                    print(f"DB error saving sent mention for {mention['id']}: {db_err}")

                self.queue.pop(0)
                print(f"[Bot] Finished processing mention id={mention.get('id')} - removed from queue")
            except Exception as e:
                print(f"Error processing mention {mention}: {e}")
            finally:
                print("[Bot] answer_loop sleeping for 5m...")
                await asyncio.sleep(300)

    def addQueue(self, mention: dict[str, any]) -> None:
        # Avoid enqueuing duplicates already in memory
        try:
            mid = mention.get("id")
            if any((m.get("id") == mid) for m in self.queue):
                print(f"[Bot] Mention id={mid} already in queue. Skipping enqueue.")
                return
        except Exception:
            pass

        # ignore if duplicate, only queue if newly inserted
        try:
            cursor = self.db.execute_query(
                "INSERT OR IGNORE INTO received_mentions (id, author_id, text) VALUES (?, ?, ?)",
                (mention.get("id"), mention.get("author_id"), mention.get("text")),
            )
            inserted = getattr(cursor, "rowcount", 0) == 1
            if not inserted:
                return
        except Exception as db_err:
            print(f"DB error saving received mention {mention.get('id')}: {db_err}")
            return

        try:
            text_val = mention.get("text") or ""
            character_raw: str | None = getCharacterFromMention(text_val)
            if not character_raw: return
            else:
                # Log detection of properly formatted mention before validation
                try:
                    text_preview = text_val.replace('\n', ' ')[:140]
                    print(f"[Bot] Candidate mention id={mention.get('id')} character={character_raw} text={text_preview}")
                except Exception:
                    print(f"[Bot] Candidate mention id={mention.get('id')} character={character_raw}")

            character_request = request(
                method="GET",
                url=os.getenv("SERVER_ENDPOINT") + f"/api/search/character/full/?q={character_raw}",
                headers={"Authorization": f"Bearer {os.getenv('SERVER_AUTH_TOKEN')}"}
            )
            cdata = character_request.json()
            results = cdata.get("results", [])

            if len(results) > 0:
                char = results[0]

            if char:
                mention["_char"] = char
            else:
                print(f"[Bot] Character '{character_raw}' not found by API for mention id={mention.get('id')}. Skipping.")
                return
        except Exception as e:
            print(f"[Bot] Character validation failed for mention id={mention.get('id')}: {e}")
            return

        self.queue.append(mention)

        # Only log valid mentions with correct format
        try:
            text_preview = (mention.get('text') or '').replace('\n', ' ')[:140]
            print(f"[Bot] Valid mention id={mention.get('id')} character={character_raw} text={text_preview}")
        except Exception:
            print(f"[Bot] Valid mention id={mention.get('id')} character={character_raw}")