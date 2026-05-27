#!/usr/bin/env python3
"""
Doll Identifyer — local dev server.
Zero external dependencies — uses only Python stdlib.

Usage:
  1. Add your Anthropic API key to api-key.txt
  2. Run:   python3 server.py
  3. Open:  http://localhost:3000
"""

import http.server
import json
import os
import ssl
import urllib.request
import urllib.error
from pathlib import Path

_ssl_ctx = ssl._create_unverified_context()

PORT = int(os.environ.get("PORT", 3000))
SERVE_DIR = Path(__file__).parent


def load_api_key():
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    txt_file = SERVE_DIR / "api-key.txt"
    if txt_file.exists():
        key = txt_file.read_text().strip().strip("\"'")
        if key and not key.startswith("paste"):
            return key
    env_file = SERVE_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line.startswith("ANTHROPIC_API_KEY="):
                return line.split("=", 1)[1].strip().strip("\"'")
    return None


IDENTIFY_DOLL_PROMPT = """You are an expert antique doll appraiser and collector with encyclopedic knowledge spanning all eras and origins.

Your PRIMARY reference is "The Collector's Encyclopedia of Dolls" by Dorothy S., Elizabeth A., and Evelyn Jane Coleman (Crown Publishers). If the doll cannot be definitively identified using the Coleman Encyclopedia, cross-reference these secondary sources in order of preference:
1. "Blue Book Dolls & Values" by Jan Foulke (Hobby House Press)
2. "Antique & Collectible Dolls" by Judith Izen
3. Auction records from Theriault's Antique Doll Auctions, Morphy Auctions, and Heritage Auctions
4. General collector knowledge and historical manufacturing records

Carefully examine every visible detail in the image:
- HEAD: Material (bisque, china, papier-mâché, composition, hard plastic, vinyl, celluloid, poured wax, glazed china), head type (shoulder head, socket head, swivel head)
- BODY: Construction material and type (kid leather, cloth, composition, wood, fully jointed, partially jointed, wire armature, Gesland-type)
- FACE: Eye type (blown glass set eyes, sleep/flirty eyes, painted eyes), eye color, brow style, mouth (open showing teeth, closed, slightly parted, modeled lips), complexion
- MARKINGS: Any letters, numbers, symbols on neck/head/back — look for e.g. "S & H", "DEP", "SFBJ", "AM", "K★R", "Armand Marseille", "Simon & Halbig", "Heinrich Handwerck", "Jumeau", "BRU Jne", "Steiner"
- HAIR: Type (molded painted, mohair wig, human hair wig, caracul wig, fleecy wig), color, style
- CLOTHING & ACCESSORIES: Era, style, any visible labels or tags

Return ONLY valid JSON — no markdown, no code fences, no extra text. Use this exact structure:

{
  "dollName": "Collector name, e.g. 'French Bisque Bébé' or 'German Bisque Shoulder Head Lady Doll'",
  "maker": "Manufacturer name, e.g. 'Jumeau', 'Simon & Halbig', 'Armand Marseille', or 'Unknown'",
  "era": "Date range, e.g. '1880–1900' or 'circa 1885'",
  "origin": "Country, e.g. 'France', 'Germany', 'United States'",
  "material": "e.g. 'Bisque socket head, fully ball-jointed composition body'",
  "markings": "Exactly what you can see, e.g. 'S & H 1079 DEP Germany 8½' or 'None visible in image'",
  "confidence": "high",
  "primarySource": "The source that confirmed identification, e.g. \"The Collector's Encyclopedia of Dolls, Coleman\" or \"Blue Book Dolls & Values, Foulke, 18th Ed.\"",
  "overview": "Three rich paragraphs separated by double newlines:\\n\\n(1) What you identified and the specific visual evidence — markings, head shape, eye style, body type, construction details. (2) Historical context: who made this type of doll, when, in what manufacturing tradition, and how it fits into doll history. (3) Collector significance: rarity, desirability, what collectors look for in this type, and what makes this example notable.",
  "condition": "Very Good",
  "conditionNotes": "Specific observations: hairline cracks, repairs, replaced parts, crazing, paint wear, wig condition, body repairs. Be precise and objective.",
  "estimatedValue": "$400–$800",
  "ebayListing": {
    "title": "eBay title max 80 characters — lead with material and type, include maker if known, era: e.g. 'Antique Bisque Socket Head Doll Simon Halbig 1890s Ball Jointed Body Sleep Eyes'",
    "category": "Dolls & Bears > Dolls > Antique (Pre-1930)",
    "condition": "Used",
    "conditionDescription": "2–3 sentences written for a buyer describing condition objectively and reassuringly. Note any wear consistent with age as expected.",
    "description": "5–6 paragraphs for the eBay listing body: (1) What this doll is — identification and key attributes. (2) Maker and historical background. (3) Complete physical description head to toe — face, eyes, hair, body, clothing. (4) Condition in detail. (5) Collector appeal — why someone would want this piece, rarity, display potential. (6) Brief closing note about careful packaging and shipping.",
    "keywords": ["antique doll", "bisque doll", "include 6 more highly specific search terms for this exact doll type, maker, era, and features"]
  }
}

Allowed values:
- confidence: "high" | "medium" | "low"
- condition: "Mint" | "Excellent" | "Very Good" | "Good" | "Fair" | "Poor"

If no doll is clearly visible: set dollName to "No doll detected", explain what you see in overview.
If identification is uncertain: provide your best assessment with confidence "low" or "medium", note alternative identifications in the overview.
Estimated value should reflect current collector market prices for this type and condition."""


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SERVE_DIR), **kwargs)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_POST(self):
        if self.path == "/api/identify-doll":
            self._handle(IDENTIFY_DOLL_PROMPT)
        else:
            self.send_error(404)

    def _handle(self, prompt):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length))
            self._call_claude(prompt, body)
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def _call_claude(self, prompt, body):
        try:
            api_key = load_api_key()
            if not api_key:
                self._send_json(400, {"error": "ANTHROPIC_API_KEY not set. Add it to api-key.txt."})
                return

            payload = json.dumps({
                "model": "claude-opus-4-7",
                "max_tokens": 3000,
                "messages": [{
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": body["mediaType"],
                                "data": body["image"],
                            },
                        },
                        {"type": "text", "text": prompt},
                    ],
                }],
            }).encode()

            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=payload,
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
            )

            with urllib.request.urlopen(req, context=_ssl_ctx) as resp:
                result = json.loads(resp.read())

            text = result["content"][0]["text"].strip()
            if text.startswith("```"):
                parts = text.split("```")
                text = parts[1] if len(parts) > 1 else parts[0]
                if text.startswith("json"):
                    text = text[4:]
            text = text.strip()

            self._send_json(200, json.loads(text))

        except urllib.error.HTTPError as e:
            self._send_json(500, {"error": f"Anthropic API error: {e.read().decode()}"})
        except json.JSONDecodeError as e:
            self._send_json(500, {"error": f"Could not parse response: {e}"})
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def _send_json(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def log_message(self, fmt, *args):
        print(f"  {self.address_string()}  {fmt % args}")


if __name__ == "__main__":
    api_key = load_api_key()
    status = "✓ API key loaded" if api_key else "⚠  No API key — add ANTHROPIC_API_KEY to api-key.txt"
    print(f"\n  🪆 Doll Identifyer")
    print(f"  {status}")
    print(f"  Running at http://localhost:{PORT}\n")
    with http.server.HTTPServer(("", PORT), Handler) as httpd:
        httpd.serve_forever()
