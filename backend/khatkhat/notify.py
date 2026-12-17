"""Message texts and how they are delivered."""
import json
import urllib.request

TEXT = {
    "en": {
        "alert": "🚨 {bather} is not answering from {place}. Go and check now. Tap below to say you're going.",
        "claimed": "{by} is going to check on {bather}.",
        "answered": "{bather} answered and is fine. The timer has restarted.",
        "out": "{bather} is out and safe. The alert is over.",
        "safe": "{by} confirmed that {bather} is safe. The alert is over.",
        "unresolved": "🚨 Nobody has confirmed that {bather} is safe ({place}). Alerts are stopping. "
                      "Go now and call 112.",
        "test": "Test from Khat-Khat ({place}). Alerts will reach you here. Keep notifications on for this chat.",
        "button": "Open",
    },
    "hi": {
        "alert": "🚨 {bather} जवाब नहीं दे रहे। जगह: {place}। अभी जाकर देखें। जा रहे हैं तो नीचे दबाएँ।",
        "claimed": "{by} अब {bather} को देखने जा रहे हैं।",
        "answered": "{bather} ने जवाब दिया, सब ठीक है। टाइमर फिर से चालू है।",
        "out": "{bather} बाहर आ गए हैं और ठीक हैं। अलर्ट खत्म।",
        "safe": "{by} ने बताया कि {bather} ठीक हैं। अलर्ट खत्म।",
        "unresolved": "🚨 किसी ने नहीं बताया कि {bather} ठीक हैं या नहीं ({place})। अलर्ट बंद हो रहे हैं। "
                      "अभी जाएँ और 112 पर कॉल करें।",
        "test": "Khat-Khat का टेस्ट ({place})। अलर्ट यहीं आएँगे। इस चैट की नोटिफिकेशन चालू रखें।",
        "button": "खोलें",
    },
}


def render(kind, lang, **values):
    return TEXT.get(lang, TEXT["en"])[kind].format(**values)


class ConsoleNotifier:
    """Local runs: prints instead of sending. Contacts count as linked straight away."""
    auto_link = True

    def send(self, chat_id, text, url=None, button=None):
        print(f"\n[to {chat_id}] {text}" + (f"\n    {url}" if url else ""), flush=True)


class TelegramNotifier:
    auto_link = False

    def __init__(self, token):
        self.token = token

    def send(self, chat_id, text, url=None, button=None):
        body = {"chat_id": chat_id, "text": text}
        if url:
            body["reply_markup"] = {"inline_keyboard": [[{"text": button, "url": url}]]}
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=4) as response:
            response.read()
