"""Small guest-only GTK metadata bundle, pinned from signed Ubuntu APT indexes."""
import base64
import hashlib
import urllib.request

from .vm import home

PACKAGES = [
 ('g/gtk+3.0/gir1.2-gtk-3.0_3.24.41-4ubuntu1.3_amd64.deb', '2eafb3b246cafd0ab14183ee1f520a1733a2ca990327d5486259a23e392c713a'),
 ('a/at-spi2-core/gir1.2-atk-1.0_2.52.0-1build1_amd64.deb', '7181a43bc2d250f260872d322357896f5e4840aff3eee44f56936a0d2f8f369d'),
 ('p/pango1.0/gir1.2-pango-1.0_1.52.1+ds-1build1_amd64.deb', 'd410f1648893f8c13bab5ff1fc7e3656b500c23890aeb88b79a0c6bbffef2b79'),
 ('g/gdk-pixbuf/gir1.2-gdkpixbuf-2.0_2.42.10+dfsg-3ubuntu3.3_amd64.deb', 'd3043a9a50b907f774f0f31903b4d2bcec61f8a88bc3aeecaceda57faa6a0921'),
 ('h/harfbuzz/gir1.2-harfbuzz-0.0_8.3.0-2build2_amd64.deb', 'a12fea17a9928cad074436d4178b3ac827a4245e253f9a71009557e1c6f34cfb'),
 ('g/gobject-introspection/gir1.2-freedesktop_1.80.1-1_amd64.deb', '49944f1fc427b839b55b01c3764ea1c01affa44cacdafdd67f30d31363b178e7'),
 ('h/harfbuzz/libharfbuzz-gobject0_8.3.0-2build2_amd64.deb', '852ead77ff5695f7e5ccde583d2339fde63220f8fc60a507278918db551a56ce'),
 ('p/pango1.0/libpangoxft-1.0-0_1.52.1+ds-1build1_amd64.deb', 'ec0d4711e958ab6dc09ad52b48c55f8d8a549e73e8b19eb2cf483b2cfd0e57ab'),
]


def stage():
    directory = home() / 'ui-deps'
    directory.mkdir(exist_ok=True)
    payload = []
    for suffix, sha in PACKAGES:
        name = suffix.rsplit('/', 1)[1]
        path = directory / name
        if not path.exists():
            with urllib.request.urlopen('https://archive.ubuntu.com/ubuntu/pool/main/' + suffix, timeout=30) as r:
                data = r.read(500001)
            if len(data) > 500000 or hashlib.sha256(data).hexdigest() != sha:
                raise ValueError('Guest dependency digest/size mismatch')
            path.write_bytes(data)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError('Cached guest dependency changed')
        payload.append({'name': name, 'sha256': sha, 'data': base64.b64encode(data).decode()})
    return payload
