# 字典查询与机器翻译（谷歌 / DeepSeek），供前端接口和节点共用
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from functools import lru_cache

NODE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(NODE_DIR, "data", "tags.json")
CONFIG_FILE = os.path.join(NODE_DIR, "config.json")

CJK = re.compile(r"[㐀-鿿豈-﫿]")
PINYIN_RESIDUE = re.compile(r"^[a-z']+\s*(?=[㐀-鿿])")
WEIGHT = re.compile(r"^(\s*[(\[{]*)(.*?)((?::[\d.]+)?[)\]}]*\s*)$", re.S)
KEEP_UNDERSCORE = {"0_0", "(o)_(o)", "+_+", "+_-", "._.", "<o>_<o>", "<|>_<|>", "=_=", ">_<", "3_3", "6_9", ">_o",
                   "@_@", "^_^", "o_o", "u_u", "x_x", "|_|", "||_||"}

DEFAULT_CONFIG = {
    "engine": "谷歌",  # 谷歌 / DeepSeek / 关闭
    "proxy": "",
    "deepseek_key": "",
    "deepseek_base": "https://api.deepseek.com",
    "deepseek_model": "deepseek-flash",
    "replace_underscores": True,
    "escape_parentheses": True,
}

_config = dict(DEFAULT_CONFIG)
_config_lock = threading.Lock()


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                _config.update({k: v for k, v in json.load(f).items() if k in DEFAULT_CONFIG})
        except Exception as e:  # noqa: BLE001
            print(f"[zh-tag-autocomplete] 读取 config.json 失败: {e}")


def save_config(new):
    """前端设置变化时调用，保存到 config.json，节点执行时也用这份设置"""
    with _config_lock:
        changed = False
        for k, v in new.items():
            if k in DEFAULT_CONFIG and _config.get(k) != v:
                _config[k] = v
                changed = True
        if changed:
            _translate_cached.cache_clear()
            reset_online_state()
            clear_notice()
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(_config, f, ensure_ascii=False, indent=2)


def cfg(key):
    return _config.get(key, DEFAULT_CONFIG[key])


load_config()


# ---------- 字典 ----------

class Dictionary:
    def __init__(self):
        with open(DATA_FILE, encoding="utf-8") as f:
            rows = json.load(f)
        self.by_tag = {}
        self.by_zh = {}
        self.by_alias = {}
        self.terms = []  # (所有中文词, count, tag)，用于前缀匹配
        for tag, cat, count, zh, syn, alias, _note in rows:
            self.by_tag[tag] = count
            terms = [t for t in [zh] + (syn.split("|") if syn else []) if t]
            for t in terms:
                best = self.by_zh.get(t)
                if not best or count > best[1]:
                    self.by_zh[t] = (tag, count)
            if terms:
                self.terms.append((terms, count, tag))
            for a in (alias.split("|") if alias else []):
                a = a.lower()
                best = self.by_alias.get(a)
                if not best or count > best[1]:
                    self.by_alias[a] = (tag, count)

    def best_tag(self, term):
        """中文词 → 最常用的标签：先完全匹配，再取某个中文词以它开头的标签"""
        hit = self.by_zh.get(term)
        if hit:
            return hit[0]
        best = None
        for terms, count, tag in self.terms:
            if (not best or count > best[1]) and any(t.startswith(term) for t in terms):
                best = (tag, count)
        return best[0] if best else None

    def tag_for_english(self, en):
        """译文恰好是标签/别名时（如 head out of frame）返回标签"""
        t = normalize_tag(en)
        if t in self.by_tag:
            return t
        hit = self.by_alias.get(t)
        return hit[0] if hit else None


_dict = None
_dict_lock = threading.Lock()


def get_dict():
    global _dict
    with _dict_lock:
        if _dict is None:
            _dict = Dictionary()
            print(f"[zh-tag-autocomplete] loaded {len(_dict.by_tag)} tags")
    return _dict


def normalize_tag(text):
    return re.sub(r"\\([()])", r"\1", text.strip()).replace(" ", "_").lower()


def format_tag(tag):
    if cfg("replace_underscores") and tag not in KEEP_UNDERSCORE:
        tag = tag.replace("_", " ")
    if cfg("escape_parentheses"):
        tag = re.sub(r"([()])", r"\\\1", tag)
    return tag


def format_phrase(text):
    return re.sub(r"([()])", r"\\\1", text) if cfg("escape_parentheses") else text


# ---------- 机器翻译 ----------

GOOGLE_URLS = [
    ("https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=zh-CN&tl=en&q={q}", "dict"),
    ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=zh-CN&tl=en&dt=t&q={q}", "gtx"),
]

# 在线翻译只是增强功能，不能让它长时间挡在出图流程前面。
GOOGLE_TIMEOUT_SECONDS = 2.0
DEEPSEEK_TIMEOUT_SECONDS = 4.0
ONLINE_RETRY_SECONDS = 60

DEEPSEEK_PROMPT = (
    "把下面这段 Stable Diffusion 提示词里的中文翻译成英文。"
    "如果它对应某个 Danbooru 标签，直接输出该标签（下划线换成空格，如 head out of frame）；"
    "否则输出简洁自然的英文短语。全部小写，只输出译文，不要解释、引号或句号。\n\n"
)


def _opener():
    proxy = (cfg("proxy") or "").strip()
    if proxy:
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener()  # 未设置时沿用系统环境变量 HTTP(S)_PROXY


def google_translate(text):
    q = urllib.parse.quote(text)
    last = None
    for url, kind in GOOGLE_URLS:
        try:
            req = urllib.request.Request(url.format(q=q), headers={"User-Agent": "Mozilla/5.0"})
            with _opener().open(req, timeout=GOOGLE_TIMEOUT_SECONDS) as r:
                data = json.loads(r.read().decode("utf-8"))
            if kind == "dict":
                first = data[0]  # ["译文"] 或 [["译文", "zh-CN"]]
                out = first[0] if isinstance(first, list) else first
            else:
                out = "".join(part[0] for part in data[0] if part and part[0])
            if out:
                return out
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"google translate failed: {last}")


class OnlineTranslateError(RuntimeError):
    """在线翻译没成。reason 给前端决定显示哪句提示（见 web/zh_tag_autocomplete.js 的 OFFLINE_TEXT）：
      need_api      引擎是谷歌、连不上，而且没填 DeepSeek Key —— 国内没梯子的默认情况，提醒去填 API
      google_failed 引擎是谷歌、连不上，Key 倒是填了 —— 提醒把引擎换成 DeepSeek
      missing_key   引擎是 DeepSeek 但没填 Key（谷歌也没顶上）
      auth_failed   DeepSeek 说 Key 不对        no_balance  DeepSeek 说余额不足
      unavailable   Key 填了，DeepSeek 和谷歌都连不上"""

    def __init__(self, reason, cause):
        super().__init__(f"{reason}: {cause}")
        self.reason = reason


class MissingKeyError(RuntimeError):
    pass


def has_deepseek_key():
    return bool((cfg("deepseek_key") or "").strip())


def _deepseek_problem(e):
    """DeepSeek 这次没成是哪一类：配置问题（要用户动手）还是网络问题"""
    if isinstance(e, MissingKeyError):
        return "missing_key"
    code = getattr(e, "code", None)       # urllib.error.HTTPError
    if code in (401, 403):
        return "auth_failed"
    if code == 402:
        return "no_balance"
    return "deepseek_failed"


def deepseek_translate(text):
    key = (cfg("deepseek_key") or "").strip()
    if not key:
        raise MissingKeyError("未设置 DeepSeek API Key")
    base = (cfg("deepseek_base") or "https://api.deepseek.com").strip().rstrip("/")
    model = (cfg("deepseek_model") or "deepseek-flash").strip()
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": DEEPSEEK_PROMPT + text}],
            "temperature": 0,
            "max_tokens": 300,
            "thinking": {"type": "disabled"},  # 不开思考：快且省，否则思考会占满 max_tokens 导致译文为空
        }).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(req, timeout=DEEPSEEK_TIMEOUT_SECONDS) as r:
        out = json.loads(r.read().decode("utf-8"))["choices"][0]["message"]["content"]
    out = out.strip().strip("\"'“”").strip()
    if not out:
        raise RuntimeError("DeepSeek 返回为空")
    return out


_offline_until = 0.0
_offline_reason = ""    # 进入本地模式的原因（OnlineTranslateError.reason）
_notice = ""            # 翻译成了但有事要告诉用户：DeepSeek 没配好、这次是谷歌顶上的
_online_lock = threading.Lock()
_online_attempt_lock = threading.Lock()


def reset_online_state():
    """设置变化或网络恢复时立即允许重试在线翻译。"""
    global _offline_until, _offline_reason
    with _online_lock:
        _offline_until = 0.0
        _offline_reason = ""


def clear_notice():
    global _notice
    with _online_lock:
        _notice = ""


def _online_enabled():
    with _online_lock:
        return time.monotonic() >= _offline_until


def online_status():
    """供前端显示状态；离线期间所有翻译都直接走本地词典。"""
    with _online_lock:
        remaining = max(0.0, _offline_until - time.monotonic())
        reason, notice = _offline_reason, _notice
    return {"offline": remaining > 0, "retry_after": int(remaining + 0.999),
            "reason": reason if remaining > 0 else "", "notice": notice}


def _mark_online_failure(error):
    """在线翻译失败后进入短暂本地模式，避免每个片段都重复等待超时。"""
    global _offline_until, _offline_reason
    now = time.monotonic()
    with _online_lock:
        already_offline = now < _offline_until
        _offline_until = now + ONLINE_RETRY_SECONDS
        _offline_reason = getattr(error, "reason", "") or "unavailable"
    if not already_offline:
        print(f"[zh-tag-autocomplete] 在线翻译不可用，暂时使用纯本地模式"
              f"（{ONLINE_RETRY_SECONDS} 秒后重试）: {error}")


@lru_cache(maxsize=4096)
def _translate_cached(text, engine):
    """只缓存成功结果；异常由外层转成空译文，不污染缓存。"""
    global _notice
    if engine == "关闭":
        return ""
    out, problem = None, ""
    if engine == "DeepSeek":
        try:
            out = deepseek_translate(text)
        except Exception as e:  # noqa: BLE001
            problem = _deepseek_problem(e)
            print(f"[zh-tag-autocomplete] DeepSeek 翻译失败，改用谷歌: {e}")
    if out is None:
        try:
            out = google_translate(text)
        except Exception as e:  # noqa: BLE001
            if problem in ("missing_key", "auth_failed", "no_balance"):
                reason = problem                    # 要用户动手改的，比「连不上」更该先说
            elif engine == "DeepSeek":
                reason = "unavailable"
            else:
                reason = "google_failed" if has_deepseek_key() else "need_api"
            raise OnlineTranslateError(reason, e) from e
    with _online_lock:
        # 谷歌顶上了，但 DeepSeek 没配好这件事要让用户知道；网络抖动（deepseek_failed）不提
        _notice = problem if problem in ("missing_key", "auth_failed", "no_balance") else ""
    return re.sub(r"[.。]+$", "", out.strip()).lower()


def translate(text, engine=None):
    """返回小写译文；在线失败时返回空串，让调用方保留中文并继续本地流程。"""
    engine = engine or cfg("engine")
    if engine == "关闭" or not _online_enabled():
        return ""
    try:
        # 同一时刻只尝试一个在线请求；其他请求在首个请求失败后直接走本地模式，
        # 避免并发请求各自等待超时、占满线程池。
        with _online_attempt_lock:
            if not _online_enabled():
                return ""
            out = _translate_cached(text, engine)
    except Exception as e:  # noqa: BLE001
        _mark_online_failure(e)
        return ""
    if out:
        reset_online_state()
    return out


# ---------- 整段翻译 ----------

def split_weight(seg):
    m = WEIGHT.match(seg)
    return (m.group(1), m.group(2), m.group(3)) if m else ("", seg, "")


CJK_PARTS = re.compile(r"([㐀-鿿豈-﫿]+)")


def translate_prompt(text, engine=None):
    """字典优先；只翻译中文部分，同段英文标签原样保留，失败时保留中文。"""
    d = get_dict()

    def mixed_out(term):
        direct = d.best_tag(term)
        if direct:
            return format_tag(direct)
        parts = []
        for part in CJK_PARTS.split(term):
            if not part:
                continue
            if not CJK.search(part):
                parts.append(part)  # 英文 tag、数字、权重及其他语法不交给机器翻译
                continue
            tag = d.best_tag(part)
            if tag:
                parts.append(format_tag(tag))
                continue
            try:
                en = translate(part, engine)
            except Exception as e:  # noqa: BLE001
                print(f"[zh-tag-autocomplete] {e}")
                en = ""
            if not en:
                parts.append(part)
                continue
            tag = d.tag_for_english(en)
            parts.append(format_tag(tag) if tag else format_phrase(en))

        out = ""
        for part in parts:
            # 中文与英文原本连写时，避免翻译后的英文和原英文 tag 粘在一起。
            if re.search(r"[A-Za-z0-9_]$", out) and re.match(r"[A-Za-z0-9_]", part):
                out += " "
            out += part
        return out

    def seg_out(seg):
        if not CJK.search(seg) or re.search(r"<[^>]*>", seg):
            return seg.strip()
        pre, core, post = split_weight(seg)
        term = PINYIN_RESIDUE.sub("", core.strip())
        return (pre + mixed_out(term) + post).strip()

    lines = []
    for line in text.split("\n"):
        if not CJK.search(line):
            lines.append(line)
            continue
        segs = [seg_out(s) for s in re.split(r"[,，、]", line)]
        lines.append(", ".join(segs).rstrip())  # 行尾的逗号保留为 ","
    return "\n".join(lines)
