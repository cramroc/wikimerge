# imports
import os, json, hashlib, requests
from dotenv import load_dotenv

# Translator
class DeepLTranslator:
    # initialiser
    def __init__(self):
        load_dotenv() # look for .env in project root
        api_key = os.getenv("DEEPL_API_KEY") # get api key from .env
        if not api_key: # check api_key is not empty
            raise RuntimeError(
                "DEEPL_API_KEY is missing. Add it to your .env file."
            )
        self.api_key = api_key # assign api key to translator

        # set up translation cache (avoids re-calling DeepL for text already translated)
        self.cache_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "cache", "translations.json"
        ) # project_root/cache/translations.json
        self.cache = self._load_cache() # load existing cache (empty dict if none)

    # build a unique cache key for a piece of text + its language pair
    def _cache_key(self, text, source_lang, target_lang):
        raw = source_lang + "|" + target_lang + "|" + text # combine so same text in different langs differ
        return hashlib.sha256(raw.encode("utf-8")).hexdigest() # short, stable key

    # load the translation cache from disk (json file of key -> {original, translated})
    def _load_cache(self):
        if not os.path.exists(self.cache_path): # no cache file yet
            return {}
        try:
            with open(self.cache_path, "r", encoding="utf-8") as f:
                return json.load(f) # read json text back into a python dict
        except (ValueError, OSError):
            return {} # corrupt or unreadable -> start fresh, don't crash

    # save the translation cache to disk as json
    def save_cache(self):
        os.makedirs(os.path.dirname(self.cache_path), exist_ok=True) # make sure cache/ folder exists
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=2) # write dict out as readable json

    # translate text
    def translate_text(self, text: str, source_lang: str, target_lang: str):
        # check text is not empty
        if text is None or text == "":
            raise ValueError("Text to translate cannot be empty")
        if not text.strip():
            return ""
        
        # check length of text (DeepL free tier limit is 5000 characters)
        if len(text) > 5000:
            raise ValueError("Text to translate exceeds 5000 character limit")
        
        # normalise language codes
        source_lang = self.normalise_lang_code(source_lang)
        target_lang = self.normalise_lang_code(target_lang)

        # check cache first (skip the API if we already translated this exact text)
        key = self._cache_key(text, source_lang, target_lang)
        if key in self.cache:
            return self.cache[key]["translated"] # cache hit -> return saved translation

        # choose DeepL endpoint (for now it is free)
        endpoint = "https://api-free.deepl.com/v2/translate"

        # build request data
        data = {
            "text": text,
            "source_lang": source_lang,
            "target_lang": target_lang,
        }

        # authenticate via header (DeepL no longer accepts auth_key in the body)
        headers = {"Authorization": "DeepL-Auth-Key " + self.api_key}

        # send request
        try:
            response = requests.post(endpoint, data=data, headers=headers)
        except requests.RequestException as e:
            raise RuntimeError("Error connecting to DeepL API: " + str(e))

        # error handling
        if response.status_code == 400 and "not supported" in response.text.lower():
            raise ValueError("DeepL API error: Unsupported language code(s) " + source_lang + " or " + target_lang)
        if response.status_code != 200:
            raise RuntimeError("DeepL API error " + str(response.status_code) + ": " + response.text)

        # parse response & return translated text as string
        try:
            data = response.json()
            translated_text = data["translations"][0]["text"]
            self.cache[key] = {"original": text, "translated": translated_text} # save to cache for next time
            return translated_text
        except ValueError:
            # JSON decoding error
            raise RuntimeError("Error decoding DeepL API response")

    # translate list of text in batch
    def translate_batch(self, texts: list[str], source_lang: str, target_lang: str):
        # check texts is not empty
        if texts is None or len(texts) == 0:
            raise ValueError("List of texts to translate cannot be empty")
        if all(not text.strip() for text in texts):
            raise ValueError("All texts in the list are empty or whitespace")
        
        # convert None to empty string and ensure all are strings
        texts = [("" if t is None else str(t)) for t in texts]

        # normalise language codes
        source_lang = self.normalise_lang_code(source_lang)
        target_lang = self.normalise_lang_code(target_lang)

        # split texts into cache hits (already translated) and misses (need the API)
        keys = [self._cache_key(t, source_lang, target_lang) for t in texts] # one key per text
        results = [None] * len(texts) # final translations, filled by position
        missing_indices = [] # positions whose text is not cached yet
        missing_texts = [] # the actual texts we still need to send to DeepL
        for i, key in enumerate(keys):
            if key in self.cache:
                results[i] = self.cache[key]["translated"] # cache hit -> reuse saved translation
            else:
                missing_indices.append(i) # remember where this text belongs
                missing_texts.append(texts[i])

        # only call DeepL if at least one text is uncached
        if missing_texts:
            # choose DeepL endpoint (for now it is free)
            endpoint = "https://api-free.deepl.com/v2/translate"

            # build request data (only the uncached texts)
            data = {
                "text": missing_texts,
                "source_lang": source_lang,
                "target_lang": target_lang,
            }

            # authenticate via header (DeepL no longer accepts auth_key in the body)
            headers = {"Authorization": "DeepL-Auth-Key " + self.api_key}

            # send request
            try:
                response = requests.post(endpoint, data=data, headers=headers)
            except requests.RequestException as e:
                raise RuntimeError("Error connecting to DeepL API: " + str(e))

            # error handling
            if response.status_code == 400 and "not supported" in response.text.lower():
                raise ValueError("DeepL API error: Unsupported language code(s) " + source_lang + " or " + target_lang)
            if response.status_code != 200:
                raise RuntimeError("DeepL API error " + str(response.status_code) + ": " + response.text)

            # parse response
            try:
                data = response.json()
                translated_texts = [t["text"] for t in data["translations"]]
            except ValueError:
                # JSON decoding error
                raise RuntimeError("Error decoding DeepL API response")

            # guard against a short response: without this, zip() below would stop early and leave some results[idx] as None
            if len(translated_texts) != len(missing_texts):
                raise RuntimeError(
                    "DeepL API returned " + str(len(translated_texts)) +
                    " translations for " + str(len(missing_texts)) + " requested texts"
                )

            # slot each new translation back into its original position + save to cache
            for idx, translated in zip(missing_indices, translated_texts):
                results[idx] = translated
                self.cache[keys[idx]] = {"original": texts[idx], "translated": translated}

        # return list of translated strings in the same order
        return results
    
    # normalise text code (from wikipediaapi format to DeepLTranslator format)
    def normalise_lang_code(self, lang:str):
        code = lang.strip().upper() # strip whitespace and uppercase
        if code == "SIMPLE": # simple english wikipedia -> treat as english for DeepL
            return "EN"
        return code


# function to translate paragraph (use for testing)
def translate_paragraph(paragraph, src_lang, translator):
    # return translated paragraph as string
    return translator.translate_text(paragraph, src_lang, "EN-GB")

# translate a list of texts in chunks of batch_size, (because DeepL free tier rejects requests with >50 texts).
# Translations are returned in the same order as items; an empty list is returned untouched (no API call).
def _translate_in_batches(items, src_lang, translator, batch_size=50):
    out = []
    pos = 0
    while pos < len(items):
        chunk = items[pos:pos+batch_size]
        out.extend(translator.translate_batch(chunk, src_lang, "EN-GB")) # translate chunk and append to out
        pos += batch_size
    return out

# function to translate article
def translate_article(article_dict, src_lang, translator):
    # check inputs are valid types
    if not isinstance(article_dict, dict):
        raise ValueError("Article must be a dictionary of section -> list of paragraphs")

    # empty article: nothing to translate or cache, so return early.
    if not article_dict:
        return {}

    # wrap all translation work in try/finally so cache is written exactly once, (whether run completes or a batch raises partway through).
    try:
        # translate section titles & make a mapping of old to new titles.
        # "Lead" is a synthetic English-only key inserted by article.py an is used downstream, so exempt it from translation and re-insert it verbatim.
        section_names = list(article_dict.keys())
        non_lead_names = [s for s in section_names if s != "Lead"]
        translated_non_lead = _translate_in_batches(non_lead_names, src_lang, translator)

        # build original -> translated mapping. If two source titles translate to the same string
        # suffix later ones with " (2)", " (3)", etc, so their paragraphs stay in separate sections instead of silently merging under one key.
        translated_counts = {}
        section_map = {}
        for orig, translated in zip(non_lead_names, translated_non_lead):
            translated_counts[translated] = translated_counts.get(translated, 0) + 1
            n = translated_counts[translated]
            section_map[orig] = translated if n == 1 else translated + " (" + str(n) + ")"
        if "Lead" in article_dict:
            section_map["Lead"] = "Lead" # edge case: a translated title could in theory collide with the literal "Lead"

        # prepare output with translated section keys (from section_map, so keys match the append loop below)
        out = {translated: [] for translated in section_map.values()}

        # translate subsection headings (deduplicated) across every block, so flattened
        # blocks can still be labeled with the (translated) heading they came from
        unique_headings = sorted({
            b["heading"]
            for blocks in article_dict.values() for b in blocks
            if b.get("heading")
        })
        heading_map = dict(zip(unique_headings, _translate_in_batches(unique_headings, src_lang, translator)))

        # build the output records (paragraphs and lists), collecting every string that needs
        # translating into one flat list plus a parallel "apply" fn that writes each translation
        # back into place. Lists (attached to a paragraph or standalone) keep their items.
        body_texts = [] # every string to translate, in order
        apply_fns = []  # apply_fns[k](translated) writes the k-th translation into its record

        def _slot(text, setter):
            # queue `text` for translation; `setter(translated)` places the result
            body_texts.append("" if text is None else str(text))
            apply_fns.append(setter)

        for section, blocks in article_dict.items():
            target = section_map[section]
            for i, block in enumerate(blocks):
                heading = block.get("heading") # original; resolved to translated below
                if block.get("kind") == "list":
                    rec = {
                        "kind": "list",
                        "lang": src_lang.upper(),
                        "ordered": bool(block.get("ordered")),
                        "items": list(block.get("items", [])), # overwritten with translations
                        "idx": i,
                        "heading": heading,
                    }
                    for k in range(len(rec["items"])):
                        _slot(rec["items"][k], lambda t, r=rec, k=k: r["items"].__setitem__(k, t))
                else: # paragraph ("para", or a legacy record with no "kind")
                    rec = {
                        "kind": "para",
                        "lang": src_lang.upper(),
                        "original": "" if block.get("text") is None else str(block.get("text")),
                        "translated": "", # filled below
                        "idx": i,
                        "heading": heading,
                    }
                    _slot(block.get("text"), lambda t, r=rec: r.__setitem__("translated", t))
                    attached = block.get("list") # a colon-introduced list riding on this paragraph
                    if attached:
                        rec["list"] = {"ordered": bool(attached.get("ordered")), "items": list(attached.get("items", []))}
                        for k in range(len(rec["list"]["items"])):
                            _slot(rec["list"]["items"][k], lambda t, r=rec, k=k: r["list"]["items"].__setitem__(k, t))
                out[target].append(rec)

        # translate every body string in one chunked pass (order preserved across chunks),
        # write each translation back, then resolve headings to their translated form
        translated_body = _translate_in_batches(body_texts, src_lang, translator)
        for apply_fn, translated in zip(apply_fns, translated_body):
            apply_fn(translated)
        for records in out.values():
            for rec in records:
                h = rec.get("heading")
                rec["heading"] = heading_map.get(h) if h else None

        # return translated article: section -> list of block records
        # (para: {"kind","lang","original","translated","idx","heading",[list]};
        #  list: {"kind","lang","ordered","items","idx","heading"})
        return out
    finally:
        # persist cache so future runs can reuse these translations
        # (even if exception is raised partway through, cache is still saved).
        translator.save_cache()

if __name__ == "__main__":
    # test article translation
    try:
        translator = DeepLTranslator()
        article = {
            "Introduction": [
                {"heading": None, "text": "Hola mundo"},
                {"heading": None, "text": "Este es un artículo de prueba."}
            ],
            "Content": [
                {"heading": None, "text": "La inteligencia artificial es un campo de estudio."},
                # tagged as if flattened from a subsection, to test heading translation
                {"heading": "Traducción automática", "text": "Que permite traducción automática que puede mejorar la comunicación."}
            ]
        }
        translated_article = translate_article(article, "es", translator)
        for section, records in translated_article.items():
            print("Section: " + section)
            for record in records:
                print("  Original: " + record["original"])
                print("  Translated: " + record["translated"])
                if record["heading"]:
                    print("  Heading: " + record["heading"])
    except Exception as e:
        print("Error:", e)

