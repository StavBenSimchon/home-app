"""Scribd downloader feature: vendored engine, URL helpers and download queue."""

from app.scribd.queue import FORMATS, ScribdQueue, get_scribd_queue
from app.scribd.urls import parse_scribd_url

__all__ = ["FORMATS", "ScribdQueue", "get_scribd_queue", "parse_scribd_url"]