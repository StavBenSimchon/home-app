# Vendored scribd-downloader engine

`scribd-downloader.py` is copied verbatim from
[`StavBenSimchon/scribd-downloader`](https://github.com/StavBenSimchon/scribd-downloader)
(a fork of [`themrsami/scribd-downloader`](https://github.com/themrsami/scribd-downloader), MIT).

Keep this file byte-identical to the fork so future updates are simple copies.
It is executed as a subprocess by `app.scribd.queue` (never imported), so the
hyphenated filename is fine. Unit tests for the engine itself live upstream and
in `backend/tests/engine/`.