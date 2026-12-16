"""Bedrock (Nova Micro) writes the words, Polly speaks them. Risk numbers come only from frost.py."""
import os

import boto3

MODEL_ID = os.environ.get("MODEL_ID", "us.amazon.nova-micro-v1:0")
BUCKET = os.environ.get("BUCKET")

LANGS = {"hi": "Hindi", "en": "English", "pa": "Punjabi", "mr": "Marathi", "bn": "Bengali",
         "gu": "Gujarati", "ta": "Tamil", "te": "Telugu", "kn": "Kannada"}
# Polly has Indian voices for Hindi and Indian English only; other languages get text only.
VOICES = {"hi": [("Kajal", "hi-IN", "neural"), ("Aditi", "hi-IN", "standard")],
          "en": [("Kajal", "en-IN", "neural"), ("Aditi", "en-IN", "standard")]}
# USD list prices, us-east-1
PRICE = {"in_tok": 0.035e-6, "out_tok": 0.14e-6, "neural": 16e-6, "standard": 4e-6, "translate": 15e-6}

# Vetted actions per crop; the model only phrases these, it does not invent treatments.
CROP_ACTIONS = {
    "potato": "light irrigation of furrows before sunset; cover ridges with straw mulch; smoke on the windward side after midnight",
    "mustard": "light irrigation before sunset; smoke on the windward side of the field after midnight",
    "wheat": "light irrigation before sunset; protect late-sown or flowering fields first",
    "peas": "light irrigation before sunset; cover plants with straw or polythene sheet overnight",
    "vegetables": "light irrigation; cover nursery beds and young plants with straw or polythene overnight; remove cover after sunrise",
}

SYSTEM = (
    "You are an agricultural extension officer in India writing frost advisories for small farmers. "
    "Use only the facts and actions given. Copy numbers exactly. Do not recommend chemicals or doses. "
    "Plain spoken language, no markdown, no emojis, no bullet points. At most 3 short sentences, under 60 words."
)

HINDI_CROPS = {"potato": "आलू", "mustard": "सरसों", "wheat": "गेहूं", "peas": "मटर", "vegetables": "सब्ज़ियों"}

bedrock = boto3.client("bedrock-runtime")
polly = boto3.client("polly")
s3 = boto3.client("s3")
translate = boto3.client("translate")


def write(crop, lang, place, risk):
    """Returns (text, cost_usd, source)."""
    prompt = (
        f"Location: {place}\nCrop: {crop}\nFrost risk tonight: {risk['severity']} ({risk['risk_score']}/100)\n"
        f"Lowest estimated crop-level temperature: {risk['est_ground_temp']} C around {risk['worst_hour'][11:16]}\n"
        f"Actions: {CROP_ACTIONS.get(crop, CROP_ACTIONS['vegetables'])}\n"
        f"Write the advisory in {LANGS[lang]}, telling the farmer what to do before sunset today."
    )
    try:
        r = bedrock.converse(
            modelId=MODEL_ID,
            system=[{"text": SYSTEM}],
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": 220, "temperature": 0.2},
        )
        text = r["output"]["message"]["content"][0]["text"].strip()
        u = r["usage"]
        return text, u["inputTokens"] * PRICE["in_tok"] + u["outputTokens"] * PRICE["out_tok"], "bedrock"
    except Exception as e:  # never leave a farmer without an alert
        print("bedrock failed, using template:", repr(e))
    text = fallback(crop, lang, risk)
    if lang in ("hi", "en"):
        return text, 0.0, "template"
    try:  # vetted English template -> farmer's language (deterministic, no generation)
        out = translate.translate_text(Text=text, SourceLanguageCode="en", TargetLanguageCode=lang)
        return out["TranslatedText"], len(text) * PRICE["translate"], "translate"
    except Exception as e:
        print("translate failed, sending English:", repr(e))
        return text, 0.0, "template"


def fallback(crop, lang, risk):
    tg = risk["est_ground_temp"]
    if lang == "hi":
        return (f"पाला चेतावनी: आज रात {HINDI_CROPS.get(crop, crop)} की फसल पर पाले का खतरा है, फसल के पास तापमान {tg} डिग्री तक गिर सकता है। "
                "सूर्यास्त से पहले हल्की सिंचाई करें और पौधों को पुआल से ढकें। आधी रात के बाद खेत की हवा वाली ओर धुआं करें।")
    return (f"Frost warning: {risk['severity']} frost risk tonight for your {crop}; crop-level temperature may fall to {tg} C. "
            "Lightly irrigate before sunset and cover young plants with straw. After midnight, make smoke on the windward side of the field.")


def speak(text, lang, key):
    """Synthesize MP3 to s3://BUCKET/key. Returns cost_usd, or None if no voice for this language."""
    for voice, code, engine in VOICES.get(lang, []):
        try:
            audio = polly.synthesize_speech(Text=text, VoiceId=voice, LanguageCode=code,
                                            Engine=engine, OutputFormat="mp3")["AudioStream"].read()
            s3.put_object(Bucket=BUCKET, Key=key, Body=audio, ContentType="audio/mpeg")
            return len(text) * PRICE[engine]
        except Exception as e:
            print(f"polly {voice}/{engine} failed:", repr(e))
    return None
