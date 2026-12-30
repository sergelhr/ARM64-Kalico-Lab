import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("navigation", ROOT / "lan/navigation.py")
nav = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nav)

STOCK = """server {
    listen 80 default_server;
    root /home/pi/mainsail;
    location / {
        try_files $uri $uri/ /index.html;
    }
    location /websocket { proxy_pass http://apiserver/websocket; }
}
"""

class Navigation(unittest.TestCase):
    def test_native_navigation_and_preservation(self):
        old = {"title": "Camera", "href": "/webcam/"}
        data = nav.add_navigation(json.dumps([old, {"title": "Configurator", "href": "http://old"}]))
        self.assertEqual(json.loads(data), [old, nav.ENTRY])
        self.assertEqual(nav.add_navigation(data), data)
        self.assertEqual(nav.ENTRY["href"], "/configure")
        self.assertEqual(nav.ENTRY["target"], "_self")

    def test_nginx_route_and_no_http_api(self):
        new = nav.add_redirect(STOCK)
        self.assertEqual(new.replace("\n" + nav.REDIRECT, ""), STOCK)
        self.assertIn("return 302 /configure/wizard;", new)
        self.assertIn("location ^~ /configure/ {\n        include /etc/nginx/ratos-kalico-lan-route.conf;", new)
        self.assertNotIn("proxy_pass", nav.REDIRECT)
        self.assertEqual(nav.add_redirect(new), new)

    def test_conflicts(self):
        for invalid in ("server { root /var/www; }", STOCK + STOCK,
                        STOCK.replace("location / {", "location /configure/ {")):
            with self.assertRaises(ValueError):
                nav.add_redirect(invalid)
        with self.assertRaises(ValueError):
            nav.add_navigation("{}")

    def test_install(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            site = root / "mainsail"
            theme = root / "theme"
            theme.mkdir()
            site.write_text(STOCK)
            (theme / "navi.json").write_text("{}")
            with self.assertRaises(ValueError):
                nav.install(site, theme)
            self.assertEqual(site.read_text(), STOCK)
            (theme / "navi.json").write_text("[]")
            nav.install(site, theme)
            self.assertEqual(json.loads((theme / "navi.json").read_text()), [nav.ENTRY])
            self.assertIn(nav.REDIRECT, site.read_text())

    def test_first_boot_and_access_guards(self):
        service = (ROOT / "lan/ratos-kalico-lan.service").read_text()
        self.assertIn("ConditionPathExists=!/etc/nginx/conf.d/ratos-kalico-lan.conf", service)
        self.assertIn("--automatic", service)
        self.assertNotIn("klipper.service", service)
        setup = (ROOT / "lan/install.sh").read_text()
        for guard in ("auth_basic off;", "deny all", "X-Frame-Options DENY",
                      "GET[|]/configure/wizard[|]navigate[|]document$", "ratos_lan_bad_origin",
                      "proxy_pass http://127.0.0.1:3000", "== 200", "== 403", "== 421"):
            self.assertIn(guard, setup)

    def test_no_login_or_tls_listener(self):
        setup = (ROOT / "lan/install.sh").read_text()
        for obsolete in ("auth_basic_user_file", "initial-password", "openssl req", "listen $port ssl", "https://"):
            self.assertNotIn(obsolete, setup)
        self.assertIn("auth_basic off;", setup)
        self.assertIn('"POST|http://$mdns" 0', setup)
        self.assertIn('proxy_set_header X-Forwarded-Proto http;', setup)
        self.assertIn('== 200', setup)
        overlay = (ROOT / "overlay/83-configurator-navigation").read_text()
        self.assertIn("return 503;", overlay)
        self.assertIn("LAN_HTTP=first-boot-direct-no-login", overlay)
