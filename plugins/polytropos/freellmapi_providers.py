"""FreeLLMAPI's providers for the key helper: its own list (signup URL, keyless, hidden, free tier label) from the
pinned release, with Polytropos's corrections, privacy labels and a short 'how to get the key' text.

The generated block below copies data from FreeLLMAPI (client/src/components/keys/shared.tsx and
client/src/lib/search.ts). That data is used under FreeLLMAPI's license:

MIT License

Copyright (c) 2026 Tashfeen Ahmed

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import re
from urllib.parse import urlparse

# --- generated: start (scripts/vendor_freellmapi.py writes this block from FreeLLMAPI's sources)
TAG = "v0.16.57"
# (platform, FreeLLMAPI's label, signup URL, keyless, hidden)
PLATFORMS = (
    ("aclide", "ACLIDE (shared monthly credits)", "https://aclide.com/en/dashboard/api-keys", False, True),
    ("speka", "Speka ($1 shared monthly credits)", "https://speka.me/dashboard/keys", False, False),
    ("kenari", "Kenari (shared daily free chat and images)", "https://kenari.id", False, False),
    ("kiosapi", "KiosAPI (shared daily free chat)", "https://kiosapi.id/dashboard/keys", False, False),
    ("beatapi", "BeatAPI (JEV decisions; temporary free offer)", "https://beatapi.io", False, False),
    ("halx", "HAL-X (keyless decisions)", "https://hal-x.ai", True, False),
    ("aisense", "AI SENSE (keyless decisions)", "https://www.aisense.no/free-public-api-decide-api-endpoint", True, False),
    ("classifierdev", "classifier.dev (keyless decisions)", "https://classifier.dev/developers", True, False),
    ("tanod", "Tanod (keyless, shared daily calls)", "https://tanod.dev/pricing/", True, False),
    ("nutrient", "Nutrient (use Free with paid overages off)", "https://dashboard.nutrient.io", False, False),
    ("apinex", "APINex (shared daily free chat and decisions)", "https://apinex.bond/keys", False, False),
    ("onomeo", "onomeo (30 free calls / 5 hours, shared)", "https://onomeo.com/dashboard", False, False),
    ("iteracompute", "IteraCompute (30M free tokens / month, shared)", "https://iteracompute.com/free/", False, False),
    ("typhoon", "Typhoon (free research API)", "https://playground.opentyphoon.ai", False, False),
    ("plugsky", "Plugsky (free chat aliases)", "https://plugsky.com/dashboard", False, False),
    ("inferbase", "Inferbase (shared monthly and daily allowance)", "https://inferbase.ai", False, False),
    ("simplellm", "SimpleLLM (shared hourly and daily free quota)", "https://app.simplellm.eu", False, False),
    ("llmtr", "LLMTR (daily free-model quotas)", "https://llmtr.com", False, False),
    ("gizmo", "Gizmo (monthly free-model requests)", "https://gizmoplatforms.com/developers", False, False),
    ("blockrun", "BlockRun (zero-priced models)", "https://user.blockrun.ai/dashboard/keys", False, False),
    ("moondream", "Moondream ($5 shared monthly credits)", "https://moondream.ai/c/cloud/api-keys", False, False),
    ("jamai", "JamAI Base (monthly ELLM allowance)", "https://cloud.jamaibase.com", False, False),
    ("nabh", "nabh.cloud (50 shared monthly credits)", "https://app.nabh.cloud", False, False),
    ("zro", "Zro / MoonMath.ai (shared daily free usage)", "https://zro.moonmath.ai/api-keys", False, False),
    ("novai", "NovAI (daily free chat + video quota)", "https://aiapi-pro.com", False, False),
    ("apify", "Apify (Free plan · shared monthly video credit)", "https://console.apify.com/settings/integrations", False, False),
    ("varosity", "Varosity (one-time $1.50 starter credit)", "https://varosity.ai/app/keys/api-keys", False, False),
    ("speechflow", "SpeechFlow (file transcription)", "https://speechflow.io", False, False),
    ("meldport", "Meldport (monthly free tokens)", "https://console.meldport.com", False, False),
    ("rime", "Rime (shared monthly TTS / transcription credits)", "https://app.rime.ai", False, False),
    ("typecast", "Typecast (15K credits/month; non-commercial, attribution required)", "https://studio.typecast.ai/developers/api", False, False),
    ("cartesia", "Cartesia (20K shared credits/month; non-commercial Free plan)", "https://play.cartesia.ai/keys", False, False),
    ("silvr", "SilvR AI ($3.50 shared daily allowance)", "https://dashboard.silvrai.net", False, False),
    ("freetts", "FreeTTS (personal use only; watermarked TTS)", "https://freetts.org/dashboard?section=api-keys", False, False),
    ("freeinference", "FreeInference (research; requests logged)", "https://freeinference.org", False, False),
    ("freemodel", "FreeModel (monthly allowance; Telegram verification)", "https://freemodel.in/dashboard", False, False),
    ("google", "Google AI Studio", "https://aistudio.google.com/apikey", False, False),
    ("groq", "Groq", "https://console.groq.com/keys", False, False),
    ("cerebras", "Cerebras", "https://cloud.cerebras.ai", False, False),
    ("sail", "Sail Research ($5 monthly with payment method)", "https://app.sailresearch.com", False, False),
    ("electronhub", "ElectronHub (shared weekly credits)", "https://app.electronhub.ai", False, False),
    ("experiential", "Experiential Labs (shared monthly credits)", "https://platform.experientiallabs.ai", False, False),
    ("router9", "Router9 (shared monthly credits)", "https://www.router9.com", False, False),
    ("septor", "Septor Labs (daily free-model quota)", "https://septorlabs.com/dashboard", False, False),
    ("clod", "CLōD (shared daily free requests)", "https://app.clod.io", False, False),
    ("speechify", "Speechify (monthly free TTS characters)", "https://platform.speechify.ai", False, False),
    ("freeai", "Free.ai (speech, transcription and embeddings)", "https://free.ai/account/#api-keys", False, False),
    ("roboflow", "Roboflow (CLIP embeddings; shared monthly credits)", "https://app.roboflow.com", False, False),
    ("blaze", "BlazeAPI (daily free tokens; Discord verification)", "https://blazeapi.org/dashboard", False, False),
    ("lucidity", "Lucidity Composite (daily free-model requests)", "https://composite.lucidity.sh", False, False),
    ("airforce", "Api.Airforce (daily free requests; 1 per minute)", "https://api.airforce", False, False),
    ("dreamprompting", "DreamPrompting (rolling 24h free tokens and requests)", "https://dreamprompting.com", False, False),
    ("waterfall", "Waterfall (community free models)", "https://getwaterfall.org", False, True),
    ("logfare", "Logfare (fair-use free models)", "https://logfare.ai", False, False),
    ("bai", "B.AI (promotional free model)", "https://b.ai", False, False),
    ("radeon", "AMD Radeon Cloud (free shared models)", "https://developer.amd.com.cn/radeon/tokenfactory", False, False),
    ("nvidia", "NVIDIA NIM", "https://build.nvidia.com/settings/api-keys", False, False),
    ("mistral", "Mistral", "https://console.mistral.ai/api-keys/", False, False),
    ("openrouter", "OpenRouter", "https://openrouter.ai/keys", False, False),
    ("cohere", "Cohere", "https://dashboard.cohere.com/api-keys", False, False),
    ("cloudflare", "Cloudflare Workers AI", "https://dash.cloudflare.com", False, False),
    ("zhipu", "Zhipu AI (Z.ai)", "https://z.ai/manage-apikey/apikey-list", False, False),
    ("ollama", "Ollama Cloud", "https://ollama.com/settings/keys", False, False),
    ("kilo", "Kilo Gateway (no key needed)", "https://app.kilo.ai", True, False),
    ("pollinations", "Pollinations", "https://enter.pollinations.ai", False, False),
    ("ovh", "OVH AI Endpoints (no key needed)", "https://endpoints.ai.cloud.ovh.net", True, False),
    ("llm7", "LLM7 (anon ok)", "https://llm7.io", False, False),
    ("huggingface", "HuggingFace Router", "https://huggingface.co/settings/tokens", False, False),
    ("opencode", "OpenCode Zen (paid models only)", "https://opencode.ai/auth", False, False),
    ("agnes", "Agnes AI (free key)", "https://platform.agnes-ai.com", False, False),
    ("reka", "Reka (prepaid credits)", "https://platform.reka.ai", False, False),
    ("siliconflow", "SiliconFlow (image + TTS)", "https://siliconflow.com", False, False),
    ("routeway", "Routeway (free key)", "https://routeway.ai", False, False),
    ("bazaarlink", "BazaarLink (free key)", "https://bazaarlink.ai", False, False),
    ("ainative", "AINative Studio (paid credits)", "https://ainative.studio", False, True),
    ("aion", "Aion Labs (free key)", "https://www.aionlabs.ai", False, False),
    ("requesty", "Requesty (free key)", "https://www.requesty.ai", False, False),
    ("navy", "NavyAI (free key)", "https://api.navy", False, False),
    ("nara", "NaraRouter (free key)", "https://router.bynara.id", False, False),
    ("sealion", "SEA-LION (free key)", "https://sea-lion.ai", False, False),
    ("orcarouter", "OrcaRouter (free key)", "https://www.orcarouter.ai", False, False),
    ("unorouter", "UnoRouter (free key)", "https://unorouter.com", False, False),
    ("xkiro", "xKiro (free key)", "https://xkiro.com", False, False),
    ("anyapi", "AnyAPI (free key)", "https://anyapi.ai", False, False),
    ("powertokens", "PowerTokens (free: glm-4.7-flash)", "https://www.powertokens.ai", False, False),
    ("puter", "Puter (use a dedicated free account token)", "https://puter.com/dashboard", False, False),
    ("cheapllm", "cheapllm.shop (free: DeepSeek V4.1 Flash)", "https://cheapllm.shop/signup", False, False),
    ("llmkiwi", "LLM.kiwi (free: auto router)", "https://llm.kiwi/dashboard", False, False),
    ("tokenreply", "TokenReply (free models)", "https://www.tokenreply.com/console/token", False, False),
    ("modelscope", "ModelScope (free key, needs Aliyun cn binding)", "https://modelscope.cn/my/myaccesstoken", False, False),
    ("aihorde", "AI Horde (no key needed, slow)", "https://aihorde.net/register", True, False),
    ("qianfan", "Baidu Qianfan (free ERNIE, needs cn real-name)", "https://console.bce.baidu.com/qianfan/overview", False, False),
    ("volcengine", "Volcengine Ark (free daily, needs cn real-name)", "https://console.volcengine.com/ark", False, False),
    ("longcat", "LongCat (free daily, email signup ok)", "https://longcat.chat/platform", False, False),
    ("xfyun", "iFlytek Spark (free Lite, needs cn real-name)", "https://console.xfyun.cn", False, False),
)
SEARCH_PROVIDERS = (
    ("tavily", "Tavily (1,000 searches/month)", "https://app.tavily.com/home", False, False),
    ("exa", "Exa ($10 search credits/month)", "https://dashboard.exa.ai/api-keys", False, False),
    ("firecrawl", "Firecrawl (1,000 credits/month)", "https://www.firecrawl.dev/app/api-keys", False, False),
    ("linkup", "Linkup (€5 credits/month)", "https://app.linkup.so/api-keys", False, False),
    ("parallel", "Parallel (no key needed)", "https://platform.parallel.ai", True, False),
    ("serpsearch", "SerpSearch (1,000 searches/month)", "https://serpsearch.com/dashboard/api-keys", False, False),
    ("keenable", "Keenable (no key needed)", "https://keenable.ai", True, False),
    ("brave", "Brave Search (free monthly credits)", "https://api-dashboard.search.brave.com/app/keys", False, False),
    ("outcrawl", "Outcrawl (1,000 credits/month)", "https://outcrawl.ai/console/keys", False, False),
    ("tinyfish", "TinyFish (free, 500 searches/hour)", "https://agent.tinyfish.ai/api-keys", False, False),
)
# --- generated: end

# Polytropos's corrections, checked against the providers' own pages on 2026-12-02. FreeLLMAPI still lists these.
NOT_FREE = {
    "mistral": "Mistral's free mode includes no API use: its keys answer HTTP 402 (code 2314).",
    "cerebras": "Only a $5 trial that expires after 30 days.",
    "huggingface": "Free accounts get no monthly Inference credits.",
    "ollama": "Ollama Cloud has no free plan, only pay-as-you-go credits.",
    "opencode": "Paid models only; its free models work only in the OpenCode app.",
    "reka": "Prepaid credits only.",
    "sail": "The $5 a month needs a payment method on file.",
}
RETIRED = {
    "sambanova": "SambaNova's free tier is gone, and FreeLLMAPI no longer offers it.",
    "github": "GitHub Models was removed from FreeLLMAPI.",
}

# What a provider may do with your prompts. Only what the providers say themselves (see docs/dev/freellmapi.md).
PRIVACY = {
    "kilo": {"logs": True, "trains": True, "human_review": False,
             "note": "Kilo logs prompts and outputs and uses them for training."},
    "aihorde": {"logs": True, "trains": False, "human_review": False,
                "note": "Volunteer workers run the models, so each prompt goes to a stranger's computer."},
    "ovh": {"logs": True, "trains": False, "human_review": False,
            "note": "Anonymous use without an account, so no agreement covers what happens to your prompts."},
    "freeinference": {"logs": True, "trains": False, "human_review": False,
                      "note": "FreeInference logs requests for research."},
    "google": {"logs": True, "trains": True, "human_review": True,
               "note": "Outside the EEA, the UK and Switzerland, Google uses free-tier prompts to improve its "
                       "products, and human reviewers can read them."},
    "openrouter": {"logs": False, "trains": True, "human_review": False,
                   "note": "Many free models work only with the training switch on at openrouter.ai/settings/privacy, "
                           "so those providers may train on your prompts."},
}
# Off on a new managed install, and what the privacy action turns off: they log or train on prompts.
OFF_BY_DEFAULT = ("kilo", "aihorde", "ovh")

# How to get the key, with the trip-ups. Providers without an entry get a sentence built from their signup page.
KEY_HELP = {
    "google": "Create a key in Google AI Studio. The free tier covers the Flash and Flash-Lite models; current Pro "
              "models have no free tier.",
    "groq": "Create a key in the Groq console. Free use is about 30 requests a minute and 1,000 a day per model "
            "(14,400 on llama-3.1-8b-instant); console.groq.com/settings/limits has the exact numbers.",
    "openrouter": "Create a key on openrouter.ai. Free models allow 20 requests a minute and 50 a day until you buy "
                  "10 credits, and many answer 'No endpoints found matching your data policy' until you allow "
                  "training at openrouter.ai/settings/privacy.",
    "cloudflare": "Paste your Account ID and an API token with the Workers AI permission as account_id:api_token. "
                  "The free tier is 10,000 Neurons a day, reset at 00:00 UTC.",
    "zhipu": "Create a key at z.ai. GLM-4.7-Flash, GLM-4.5-Flash and GLM-4.6V-Flash are free; domestic and global "
             "keys differ, and FreeLLMAPI detects which one you have.",
    "cohere": "Create a trial key in the Cohere dashboard: 1,000 calls a month at 20 a minute.",
    "nvidia": "Join the NVIDIA Developer Program and create a key. It is free for prototyping only, about 40 requests "
              "a minute across the credit pool.",
    "kilo": "No key needed: about 200 requests an hour per IP address. Kilo logs prompts and outputs for training.",
    "ovh": "No key needed: 2 requests a minute per IP address per model.",
    "aihorde": "No key needed. It is a volunteer queue, slow and without tools; a registered key raises your priority.",
    "llm7": "Works without a key for basic models, about 100 requests an hour.",
    "pollinations": "A key is now required: create one at enter.pollinations.ai.",
    "agnes": "Its models are free for now; it answers 429 above about 30 requests at once.",
    "routeway": "About 5 requests a minute.",
    "bazaarlink": "Only its auto:free route is free.",
    "requesty": "200 requests a day.",
    "navy": "150K tokens a day at 20 requests a minute.",
    "nara": "Signing up needs Telegram verification.",
    "sealion": "Sign in with Google; 10 requests a minute.",
    "orcarouter": "Its limits are not published.",
    "unorouter": "Only its :free models, with a per-minute cap.",
    "xkiro": "5M tokens a day.",
    "anyapi": "It advertises 100K tokens a day, but FreeLLMAPI got no free request served when it tested in August "
              "2026.",
    "powertokens": "glm-4.7-flash is free; under load it answers 429 (code 1305).",
    "bai": "A promotion, so it can end.",
    "radeon": "A changing set of free models.",
    "siliconflow": "Free FLUX image and CosyVoice speech models.",
    "llmtr": "Verify your email first.",
    "jamai": "Needs a project id plus a personal access token.",
    "varosity": "A one-time $1.50 credit after you confirm your email.",
    "electronhub": "$0.25 of credit a week.",
    "experiential": "500 credits a month.",
    "blaze": "Signing up needs Discord verification.",
    "airforce": "1 request a minute.",
    "freeinference": "Requests are logged for research.",
    "freemodel": "Signing up needs Telegram verification.",
    "silvr": "$3.50 of credit a day.",
    "speechflow": "Paste it as keyId:keySecret.",
    "typecast": "15K credits a month, for non-commercial use with attribution.",
    "cartesia": "20K credits a month, for non-commercial use.",
    "freetts": "For personal use only; the audio is watermarked.",
    "qianfan": "Needs real-name verification on a mainland China cloud account.",
    "volcengine": "Needs real-name verification on a mainland China cloud account; 2M tokens a day per model.",
    "xfyun": "Needs real-name verification on a mainland China cloud account.",
    "modelscope": "Needs an Aliyun China-site binding; its tokens start with ms-.",
    "longcat": "Email signup works from outside China.",
    "serpsearch": "1,000 searches a month. FreeLLMAPI checks the key only once, because empty test searches got an "
                  "account revoked.",
}

_TIER = re.compile(r"^(.*?)\s*\((.+)\)\s*$")


def _split(label: str) -> tuple[str, str | None]:
    """FreeLLMAPI's label is the name plus its free tier in brackets: 'Speka ($1 shared monthly credits)'."""
    match = _TIER.match(label)
    return (match.group(1), match.group(2)) if match else (label, None)


# platform -> (platform, label, signup URL, keyless, hidden, search)
_ROWS = {row[0]: (*row, table is SEARCH_PROVIDERS) for table in (PLATFORMS, SEARCH_PROVIDERS) for row in table}


def info(platform: str, name: str | None = None) -> dict:
    """What Polytropos knows about one provider. An unknown platform (a newer FreeLLMAPI) gets the name FreeLLMAPI
    sent, and no signup link."""
    row = _ROWS.get(platform)
    label_name, tier = _split(row[1]) if row else (name or platform, None)
    signup = row[2] if row else None
    host = urlparse(signup).hostname if signup else None
    keyless = bool(row and row[3])
    help_text = NOT_FREE.get(platform) or RETIRED.get(platform) or KEY_HELP.get(platform) or (
        "No key needed." if keyless else f"Sign in at {host}, create an API key and paste it here." if host else None)
    return {"platform": platform, "name": name or label_name, "free_tier": tier, "signup_url": signup,
            "keyless": keyless, "hidden": bool(row and row[4]), "search": bool(row and row[5]),
            "free": platform not in NOT_FREE and platform not in RETIRED, "retired": platform in RETIRED,
            "privacy": PRIVACY.get(platform), "off_by_default": platform in OFF_BY_DEFAULT, "key_help": help_text}


def name(platform: str) -> str:
    """The display name: FreeLLMAPI's label without the free tier, or the platform id itself."""
    row = _ROWS.get(platform)
    return _split(row[1])[0] if row else platform


def all_providers() -> list[dict]:
    """Every provider FreeLLMAPI lists, chat first and then search, in its own order."""
    return [info(platform) for platform in _ROWS]
