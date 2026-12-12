"""Frozen CLIP encoders for local creative inspection and zero-shot placement matching."""
import hashlib
import subprocess
import urllib.request
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps
from tokenizers import Tokenizer

SCENES = ["a close-up photograph of a product", "a person demonstrating a product",
          "a phone screen showing an app", "a retail storefront or shop interior",
          "a text card with an offer", "a person speaking to camera",
          "a software interface on a computer", "a drink or plated food",
          "products arranged together on a plain background", "an outdoor lifestyle scene"]
MODEL_HASHES = {
    "tokenizer.json":"f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
    "text_model_quantized.onnx":"73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    "vision_model_quantized.onnx":"583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
}

class Viewer:
    def __init__(self, data, models):
        self.data = data
        models.mkdir(exist_ok=True, parents=True)
        files = ["tokenizer.json", "onnx/text_model_quantized.onnx", "onnx/vision_model_quantized.onnx"]
        for relative in files:
            path = models / Path(relative).name
            if not path.exists():
                target = path.with_suffix(".part")
                urllib.request.urlretrieve("https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/" + relative, target)
                target.replace(path)
            with path.open("rb") as model_file:
                if hashlib.file_digest(model_file,"sha256").hexdigest()!=MODEL_HASHES[path.name]:
                    raise ValueError("Unexpected model checksum for "+path.name)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        self.text, self.vision = [ort.InferenceSession(str(models / Path(f).name), opts, providers=["CPUExecutionProvider"]) for f in files[1:]]
        self.tokenizer = Tokenizer.from_file(str(models / files[0]))
        self.tokenizer.enable_truncation(max_length=77)
        self.calls = self.tokens = self.frames = 0

    @lru_cache(None)
    def embed(self, text):
        ids = np.array([self.tokenizer.encode(text).ids], dtype=np.int64)
        feed = {i.name: ids if i.name == "input_ids" else np.ones_like(ids) for i in self.text.get_inputs()}
        self.calls += 1
        self.tokens += ids.size
        vec = self.text.run(["text_embeds"], feed)[0][0]
        return vec / np.linalg.norm(vec)

    @lru_cache(None)
    def frame(self, relative, ms):
        path = self.data / relative
        if path.suffix.lower() == ".mp4":
            args = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-ss", str(ms / 1000),
                    "-i", str(path), "-frames:v", "1", "-vf", "scale=224:224:force_original_aspect_ratio=increase,crop=224:224",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
            raw = subprocess.check_output(args)
            if len(raw) != 224*224*3:
                return None
            img = np.frombuffer(raw, np.uint8).reshape(224,224,3)
        else:
            with Image.open(path) as im:
                img = np.asarray(ImageOps.fit(im.convert("RGB"), (224,224), method=Image.Resampling.BICUBIC))
        norm = (img / 255.0 - [0.48145466,0.4578275,0.40821073]) / [0.26862954,0.26130258,0.27577711]
        vec = self.vision.run(["image_embeds"], {"pixel_values":norm.transpose(2,0,1)[None].astype("float32")})[0][0]
        self.frames += 1
        return vec / np.linalg.norm(vec)

    @lru_cache(None)
    def inspect(self, relative, ms, cue):
        if not relative:
            return {"reference":"caption only", "score":0}
        paths=relative.splitlines()
        if len(paths)>1:
            cards=[self.inspect(path,ms,cue) for path in paths if path]
            best=max(cards,key=lambda card:card["score"])
            return dict(best,carousel_cards=len(cards))
        vec = self.frame(relative, ms)
        if vec is None:
            return {"reference":f"{relative}: no frame at {ms} ms","score":0}
        scores = [float(self.embed(s) @ vec) for s in SCENES]
        scene = SCENES[int(np.argmax(scores))]
        ref = relative + (f" at {ms/1000:g}s" if relative.endswith(".mp4") else "")
        return {"reference":ref,"visual_match":scene,"score":round(float(self.embed(cue) @ vec),5)}

