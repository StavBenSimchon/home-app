from app.scribd.urls import is_scribd_host, parse_scribd_url, redact_url, sanitize_filename


class TestParseScribdUrl:
    def test_accepts_document_links(self):
        info = parse_scribd_url("https://www.scribd.com/document/123456789/Some-Title")
        assert info is not None
        assert info["doc_id"] == "123456789"
        assert info["slug"] == "Some-Title"
        assert info["embed_url"] == "https://www.scribd.com/embeds/123456789/content"

    def test_accepts_legacy_doc_path_and_locale_subdomains(self):
        for url in [
            "https://www.scribd.com/doc/123456789/Some-Title",
            "https://de.scribd.com/document/123456789/Some-Title",
            "http://es.scribd.com/document/123456789",
        ]:
            info = parse_scribd_url(url)
            assert info is not None
            assert info["doc_id"] == "123456789"

    def test_accepts_missing_scheme_and_missing_slug(self):
        info = parse_scribd_url("scribd.com/document/123456789")
        assert info is not None
        assert info["doc_id"] == "123456789"
        assert info["slug"] == ""

    def test_embeds_content_url_is_not_a_slug(self):
        info = parse_scribd_url("https://www.scribd.com/embeds/123456789/content")
        assert info is not None
        assert info["slug"] == ""

    def test_secret_password_is_carried_into_embed_url(self):
        info = parse_scribd_url("https://www.scribd.com/doc/123/Secret?secret_password=abc%20def")
        assert info is not None
        assert info["secret_password"] == "abc def"
        assert info["embed_url"] == "https://www.scribd.com/embeds/123/content?secret_password=abc%20def"

    def test_rejects_non_scribd_and_lookalike_hosts(self):
        for url in [
            "",
            "hello",
            "https://example.com/document/123",
            "https://notscribd.com/document/123",
            "https://scribd.com.evil.com/document/123",
            "ftp://scribd.com/document/123",
            "https://www.scribd.com/",
            "https://www.scribd.com/user/alice",
            "https://www.scribd.com/document/not-a-number",
        ]:
            assert parse_scribd_url(url) is None, url

    def test_percent_encoded_slug_is_decoded(self):
        info = parse_scribd_url("https://www.scribd.com/document/123/Mein%20Titel")
        assert info is not None
        assert info["slug"] == "Mein Titel"


class TestHostAndNames:
    def test_is_scribd_host(self):
        assert is_scribd_host("scribd.com")
        assert is_scribd_host("www.scribd.com")
        assert is_scribd_host("de.scribd.com")
        assert is_scribd_host("scribd.com.")
        assert not is_scribd_host("notscribd.com")
        assert not is_scribd_host("scribd.com.evil.com")
        assert not is_scribd_host("")
        assert not is_scribd_host(None)

    def test_sanitize_filename(self):
        assert sanitize_filename('a<b>:c"/d\\e|f?g*h') == "a_b__c__d_e_f_g_h"
        assert sanitize_filename("...") == "scribd_document"
        assert sanitize_filename("") == "scribd_document"
        assert sanitize_filename("Title.") == "Title"

    def test_redact_url_hides_secret(self):
        url = "https://www.scribd.com/doc/1/Title?secret_password=hunter2"
        assert redact_url(url) == "https://www.scribd.com/doc/1/Title?secret_password=REDACTED"