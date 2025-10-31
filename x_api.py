import os
import urllib
import datetime
from typing import Any, Dict
from requests.models import Response
from requests_oauthlib import OAuth1Session
from dotenv import load_dotenv, dotenv_values

load_dotenv()

class X:
    def __init__(self) -> None:
        load_dotenv()
        self.ID: str = os.getenv("ACCOUNT_ID")
        API_KEY: str = os.getenv("API_KEY")
        API_KEY_SECRET: str = os.getenv("API_KEY_SECRET")

        # Token file path
        token_file = ".env.tokens"

        # Load saved access tokens if they exist
        access_token = None
        access_token_secret = None
        if os.path.exists(token_file):
            saved_tokens: Dict[str, str | None] = dotenv_values(token_file)
            access_token: str | None = saved_tokens.get("ACCESS_TOKEN")
            access_token_secret: str | None = saved_tokens.get("ACCESS_TOKEN_SECRET")

        if access_token and access_token_secret:
            # Reuse existing tokens
            self.oauth = OAuth1Session(
                API_KEY,
                client_secret=API_KEY_SECRET,
                resource_owner_key=access_token,
                resource_owner_secret=access_token_secret,
            )
            print("Loaded existing OAuth tokens.")
            return

        # No tokens found so performing full auth flow
        print("No existing tokens found. Performing authorization...")

        request_token_url = "https://api.twitter.com/oauth/request_token?oauth_callback=oob&x_auth_access_type=write"
        oauth = OAuth1Session(API_KEY, client_secret=API_KEY_SECRET)

        try:
            fetch_response: Dict[str, Any] = oauth.fetch_request_token(request_token_url)
        except ValueError:
            print("Could not get request token.")
            return

        resource_owner_key = fetch_response["oauth_token"]
        resource_owner_secret = fetch_response["oauth_token_secret"]

        base_authorization_url = "https://api.twitter.com/oauth/authorize"
        authorization_url = oauth.authorization_url(base_authorization_url)
        print(f"Please go here and authorize: {authorization_url}")
        verifier = input("Paste the PIN here: ")

        access_token_url = "https://api.twitter.com/oauth/access_token"
        oauth = OAuth1Session(
            API_KEY,
            client_secret=API_KEY_SECRET,
            resource_owner_key=resource_owner_key,
            resource_owner_secret=resource_owner_secret,
            verifier=verifier,
        )

        oauth_tokens = oauth.fetch_access_token(access_token_url)
        access_token = oauth_tokens["oauth_token"]
        access_token_secret = oauth_tokens["oauth_token_secret"]

        # Save tokens to .env.tokens for future use
        with open(token_file, "w") as f:
            f.write(f"ACCESS_TOKEN={access_token}\n")
            f.write(f"ACCESS_TOKEN_SECRET={access_token_secret}\n")
        print(f"Tokens saved to {token_file}.")

        self.oauth = OAuth1Session(
            API_KEY,
            client_secret=API_KEY_SECRET,
            resource_owner_key=access_token,
            resource_owner_secret=access_token_secret,
        )

    # Listen & answer to mentions
    def listen(self, last_mention_id, addQueue) -> None:
        self.last_mention_id: str | None = last_mention_id

        params: dict[str, Any] = {
            "max_results": 10,
            "tweet.fields": "author_id,created_at,conversation_id",
        }
        if self.last_mention_id is not None:
            params["since_id"] = self.last_mention_id

        base: str = "https://api.x.com/2/users/{}/mentions".format(self.ID)
        endpoint: str = base + "?" + urllib.parse.urlencode(params)
        print(f"[X] GET mentions endpoint={endpoint}")
        response: Response = self.oauth.get(endpoint)

        if response.status_code != 200:
            raise Exception(
                "Request returned an error: {} {}".format(response.status_code, response.text)
            )

        data = response.json()
        mentions = data.get("data", [])

        if not mentions:
            print("[{}] No new mentions found.".format(datetime.datetime.now().isoformat()))
            return

        for mention in reversed(mentions):
            addQueue(mention)
            self.last_mention_id = mention["id"]
        print(f"[X] Updated last_mention_id={self.last_mention_id}")

    def reply(self, mention, content) -> Any:
        try:
            print(f"[X] Posting reply to in_reply_to_tweet_id={mention['id']}")
            body: Dict[str, Any] = {
                "text": content,
                "reply": {"in_reply_to_tweet_id": mention["id"]},
            }

            response: Response = self.oauth.post(
                "https://api.twitter.com/2/tweets",
                json=body,
            )

            if response.status_code != 201:
                raise Exception(
                    "Request returned an error: {} {}".format(response.status_code, response.text)
                )

            res = response.json()
            try:
                data_obj = res.get("data") if isinstance(res, dict) else None
                print(f"[X] Reply posted id={data_obj.get('id') if isinstance(data_obj, dict) else 'n/a'}")
            except Exception:
                pass
            return res
        except Exception as e:
            print(e)
            return None

    def get_conversation_from_mention(self, mention_id: str) -> Any:
        try:
            params: dict[str, Any] = {
                "tweet.fields": "in_reply_to_user_id,author_id,created_at",
                "max_results": 16,
            }

            base: str = "https://api.x.com/2/tweets/search/recent"
            query: str = f"conversation_id:{mention_id}"
            endpoint: str = base + "?query=" + urllib.parse.quote(query) + "&" + urllib.parse.urlencode(params)
            print(f"[X] GET conversation endpoint={endpoint}")

            response: Response = self.oauth.get(endpoint)

            if response.status_code != 200:
                raise Exception(
                    "Request returned an error: {} {}".format(response.status_code, response.text)
                )

            res = response.json()
            try:
                count = len(res.get("data", [])) if isinstance(res, dict) else 0
                print(f"[X] Conversation messages count={count}")
            except Exception:
                pass
            return res
        except Exception as e:
            print(e)
            return None

    def post(self, tweet) -> Any:
        try:
            response: Response = self.oauth.post(
                "https://api.twitter.com/2/tweets",
                json={"text": tweet},
            )

            if response.status_code != 201:
                raise Exception(
                    "Request returned an error: {} {}".format(response.status_code, response.text)
                )

            return response.json()
        except Exception as e:
            print(e)
            return None
