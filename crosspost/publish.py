"""Separate, opt-in Zangar cross-publisher. Never reads the old Telegram queue."""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

TARGETS = ("telegram", "vk", "instagram", "youtube", "max")
REQUIRED = {
    "telegram": ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"),
    "vk": ("VK_ACCESS_TOKEN", "VK_GROUP_ID", "VK_API_VERSION"),
    "instagram": ("INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_ACCOUNT_ID", "INSTAGRAM_API_VERSION"),
    "youtube": ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN", "YOUTUBE_CHANNEL_ID"),
    "max": ("MAX_BOT_TOKEN", "MAX_CHAT_ID"),
}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def normalize(raw):
    require(isinstance(raw, dict), "Expected a JSON object")
    require(set(raw) <= {"id", "targets"}, "Unknown fields")
    job_id = raw.get("id", "")
    require(isinstance(job_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", job_id), "Invalid post id")
    targets = raw.get("targets")
    require(isinstance(targets, dict) and targets and set(targets) <= set(TARGETS), "Select supported targets")
    for target, post in targets.items():
        require(isinstance(post, dict), "Invalid target data")
        allowed = {"text", "photo_url", "video_url", "attachments", "video_file", "title", "privacy", "made_for_kids", "synthetic"}
        require(set(post) <= allowed, "Unknown post fields")
        text = post.get("text", "")
        require(isinstance(text, str), "text must be a string")
        for k in ("photo_url", "video_url"):
            if k in post:
                u = urlparse(post[k])
                require(u.scheme == "https" and bool(u.hostname) and not u.username and not u.password, "Only HTTPS media URLs")
        require(not ("photo_url" in post and "video_url" in post), "Choose one media type")
        if target == "telegram":
            require(set(post) <= {"text", "photo_url", "video_url"}, "Telegram: unsupported fields")
            require(bool(text or post.get("photo_url") or post.get("video_url")), "Telegram: empty post")
            require(len(text) <= (1024 if post.get("photo_url") or post.get("video_url") else 4096), "Telegram: text too long")
        elif target == "vk":
            require(set(post) <= {"text", "attachments"}, "VK: use existing uploaded attachment IDs")
            a = post.get("attachments", [])
            require(isinstance(a, list) and all(isinstance(v, str) and re.fullmatch(r"(photo|video)-?\d+_\d+",v) for v in a), "VK: invalid attachment IDs")
            require(bool(text or a), "VK: empty post")
        elif target == "max":
            require(set(post) <= {"text", "photo_url"}, "MAX: this version supports text and public image URL")
            require(bool(text or post.get("photo_url")), "MAX: empty post")
            require(len(text) <= 4000, "MAX: text too long")
        elif target == "instagram":
            require(set(post) <= {"text","photo_url","video_url"}, "Instagram: unsupported fields")
            require(bool(post.get("photo_url") or post.get("video_url")), "Instagram: media required")
            require(len(text) <= 2200, "Instagram: caption too long")
        elif target == "youtube":
            require(set(post) <= {"text","title","video_file","privacy","made_for_kids","synthetic"}, "YouTube: unsupported fields")
            require(isinstance(post.get("title"), str) and 0 < len(post["title"]) <= 100, "YouTube: title required")
            require(len(text) <= 5000, "YouTube: description too long")
            require(post.get("privacy") in ("public","private","unlisted"), "YouTube: choose visibility")
            require(type(post.get("made_for_kids")) is bool and type(post.get("synthetic")) is bool, "YouTube: choose audience and synthetic-media disclosure")
            path = Path(post.get("video_file",""))
            require(path.is_file() and path.suffix.lower() in (".mp4",".mov",".webm"), "YouTube: local video file required")
    return raw

DESTINATION = {"telegram":"TELEGRAM_CHAT_ID", "vk":"VK_GROUP_ID", "instagram":"INSTAGRAM_ACCOUNT_ID", "youtube":"YOUTUBE_CHANNEL_ID", "max":"MAX_CHAT_ID"}

def destinations(job):
    return {t:os.environ.get(DESTINATION[t],"") for t in job["targets"]}

def digest(job):
    """Bind the confirmation to the exact text, targets, and local video bytes."""
    h = hashlib.sha256(json.dumps({"job":job,"destinations":destinations(job)}, sort_keys=True, ensure_ascii=False, separators=(",",":")).encode())
    video = job["targets"].get("youtube",{}).get("video_file")
    if video:
        with open(video, "rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                h.update(block)
    return h.hexdigest()

def env(target):
    missing = [k for k in REQUIRED[target] if not os.environ.get(k)]
    require(not missing, "Missing configuration: "+", ".join(missing))
    return {k:os.environ[k] for k in REQUIRED[target]}

def json_request(method, url, **kwargs):
    import requests
    # Never include URL, request body or exception text in logs: they can contain tokens.
    try:
        response = requests.request(method, url, timeout=(15,120), allow_redirects=False, **kwargs)
        data = response.json()
        if not response.ok or response.is_redirect or not isinstance(data, dict) or data.get("error") or data.get("ok") is False:
            raise RuntimeError("API rejected request")
        return data
    except Exception:
        raise RuntimeError("API response not confirmed; verify in platform before retrying") from None

def publish(target, post, config, key):
    text = post.get("text","")
    if target == "telegram":
        api = "https://api.telegram.org/bot"+config["TELEGRAM_BOT_TOKEN"]+"/"
        chat = config["TELEGRAM_CHAT_ID"]
        # Confirm the configured identifier actually resolves to the Zangar channel.
        result = json_request("POST", api+"getChat", json={"chat_id":chat})["result"]
        require(result.get("type") == "channel" and result.get("username","").lower() == "zangar_masjid", "Telegram destination is not @zangar_masjid")
        if post.get("photo_url") or post.get("video_url"):
            kind = "photo" if post.get("photo_url") else "video"
            result = json_request("POST", api+("sendPhoto" if kind=="photo" else "sendVideo"), json={"chat_id":chat, kind:post[kind+"_url"], "caption":text})["result"]
        else:
            result = json_request("POST", api+"sendMessage", json={"chat_id":chat,"text":text})["result"]
        return {"id":str(result["message_id"]),"url":"https://t.me/zangar_masjid/"+str(result["message_id"])}
    if target == "vk":
        group = str(int(config["VK_GROUP_ID"]))
        require(int(group)>0, "VK group ID must be positive")
        data = {"owner_id":"-"+group,"from_group":1,"message":text,
                "guid":key[:16],"access_token":config["VK_ACCESS_TOKEN"],"v":config["VK_API_VERSION"]}
        if post.get("attachments"):
            data["attachments"] = ",".join(post["attachments"])
        result = json_request("POST", "https://api.vk.com/method/wall.post", data=data)["response"]
        pid = str(result["post_id"])
        return {"id":pid,"url":"https://vk.com/wall-"+group+"_"+pid}
    if target == "max":
        body={"text":text}
        if post.get("photo_url"):
            body["attachments"]=[{"type":"image","payload":{"url":post["photo_url"]}}]
        result = json_request("POST","https://platform-api2.max.ru/messages",
                              headers={"Authorization":config["MAX_BOT_TOKEN"]},
                              params={"chat_id":config["MAX_CHAT_ID"]},json=body)["message"]
        return {"id":str(result["body"]["mid"]), "url":result.get("link")}
    if target == "instagram":
        api = "https://graph.instagram.com/"+config["INSTAGRAM_API_VERSION"]+"/"
        account = config["INSTAGRAM_ACCOUNT_ID"]
        require(account.isdecimal() and re.fullmatch(r"v\d+\.\d+",config["INSTAGRAM_API_VERSION"]), "Invalid Instagram destination or API version")
        headers = {"Authorization":"Bearer "+config["INSTAGRAM_ACCESS_TOKEN"]}
        body={"caption":text}
        if post.get("video_url"):
            body.update(media_type="REELS",video_url=post["video_url"])
        else:
            body.update(image_url=post["photo_url"])
        container = json_request("POST",api+account+"/media",headers=headers,json=body)["id"]
        for _ in range(12):
            status = json_request("GET",api+container,headers=headers,params={"fields":"status_code"})["status_code"]
            if status == "FINISHED":
                break
            require(status == "IN_PROGRESS","Instagram container is not publishable")
            time.sleep(10)
        else:
            raise RuntimeError("Instagram media is still processing")
        result = json_request("POST",api+account+"/media_publish",headers=headers,json={"creation_id":container})
        return {"id":str(result["id"])}
    if target == "youtube":
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        creds = Credentials(None,refresh_token=config["YOUTUBE_REFRESH_TOKEN"],
                            token_uri="https://oauth2.googleapis.com/token",client_id=config["YOUTUBE_CLIENT_ID"],
                            client_secret=config["YOUTUBE_CLIENT_SECRET"],
                            scopes=["https://www.googleapis.com/auth/youtube.upload","https://www.googleapis.com/auth/youtube.readonly"])
        service=build("youtube","v3",credentials=creds,cache_discovery=False)
        channels=service.channels().list(part="id",mine=True).execute().get("items",[])
        require(len(channels)==1 and channels[0]["id"]==config["YOUTUBE_CHANNEL_ID"], "YouTube channel does not match configured destination")
        result=service.videos().insert(part="snippet,status",
            body={"snippet":{"title":post["title"],"description":text,"categoryId":"27"},
                  "status":{"privacyStatus":post["privacy"],"selfDeclaredMadeForKids":post["made_for_kids"],
                            "containsSyntheticMedia":post["synthetic"]}},
            media_body=MediaFileUpload(post["video_file"],resumable=True)).execute(num_retries=0)
        return {"id":str(result["id"]),"url":"https://youtu.be/"+str(result["id"]),"privacy":result.get("status",{}).get("privacyStatus")}
    raise ValueError("Unsupported target")

def execute(job, target, confirmation, ledger, publisher=publish):
    require(target in job["targets"], "Target not included in reviewed job")
    key=digest(job)
    require(confirmation == key, "Preview changed or approval hash missing")
    config=env(target)
    ledger.mkdir(parents=True, exist_ok=True)
    record=ledger / (job["id"]+"."+target+".json")
    # Exclusive reservation before any send; even a crash cannot trigger a silent duplicate.
    try:
        with record.open("x",encoding="utf-8") as f:
            json.dump({"status":"pending","digest":key},f)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        raise ValueError("This post ID already has an attempt for this target; inspect the ledger and platform") from None
    try:
        result=publisher(target,job["targets"][target],config,key)
        require(bool(result.get("id")),"Missing returned post ID")
        record.write_text(json.dumps({"status":"sent","digest":key,"result":result},ensure_ascii=False),encoding="utf-8")
        return result
    except Exception:
        # Leave pending on any uncertain outcome. Never automatically retry.
        raise RuntimeError("Publication not confirmed. Inspect the destination; the attempt remains locked.") from None

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("job",type=Path)
    parser.add_argument("--target",choices=TARGETS)
    parser.add_argument("--confirm",help="Exact SHA256 from reviewed preview; triggers one publication only")
    parser.add_argument("--ledger",type=Path,default=Path.home()/".zangar-crosspost-ledger")
    args=parser.parse_args()
    job=normalize(json.loads(args.job.read_text(encoding="utf-8")))
    if args.confirm:
        require(bool(args.target),"Choose a single target explicitly")
        result=execute(job,args.target,args.confirm,args.ledger)
        print(json.dumps(result,ensure_ascii=False))
    else:
        print(json.dumps({"mode":"preview only","job":job,"destinations":destinations(job),"approval_digest":digest(job),
            "configuration":{t: [k for k in REQUIRED[t] if not os.environ.get(k)] for t in job["targets"]}},ensure_ascii=False,indent=2))

if __name__=="__main__":
    try:
        main()
    except (ValueError,RuntimeError,OSError,TypeError,KeyError) as ex:
        # Error messages originating in the preview contain no tokens. A live attempt is sanitized.
        print("STOP: "+str(ex),file=sys.stderr)
        sys.exit(1)
