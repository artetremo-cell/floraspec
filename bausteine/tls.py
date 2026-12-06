# Baustein von Planty healthcare: HTTPS: Zertifikat, TLS-Kontext, Server mit Verbindungsgrenzen.
# Kein eigenständiges Modul: planty.py lädt alle Bausteine der Reihe nach in einen gemeinsamen
# Namensraum (wie früher die eine große Datei). Reihenfolge und Übersicht: bausteine/README.md

TLS_VERSION = 3          # 3: von Plantys eigener Zertifizierungsstelle unterschrieben (vorher selbst signiert)
TLS_TAGE = 825           # Apple (iPhone/iPad/Mac) lehnt länger gültige Server-Zertifikate ganz ab
TLS_ERNEUERN_TAGE = 30   # so lange vor Ablauf erzeugt Planty selbst ein neues (ohne Neustart)
CA_TAGE = 3650           # die Zertifizierungsstelle: einmal auf jedem Gerät eintragen, dann 10 Jahre Ruhe
# Wofür Plantys Zertifizierungsstelle überhaupt unterschreiben darf (X.509 „Name Constraints“, von allen
# Browsern beachtet): nur dieser Rechner und private Adressen. Selbst wer ihren Schlüssel stiehlt, kann damit
# keine Zertifikate für Banken oder andere Seiten im Internet fälschen.
CA_NETZE = ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
            "::1/128", "fc00::/7", "fe80::/10")
CA_ENDUNGEN = ("", ".local", ".lan", ".home", ".fritz.box", ".speedport.ip", ".localdomain", ".home.arpa")


def ca_dns_namen(name):
    return ["localhost"] + [name + e for e in CA_ENDUNGEN]


def tls_ips():
    """IP-Adressen fürs Server-Zertifikat – nur private (öffentliche würde die Zertifizierungsstelle ablehnen)."""
    ips = ["127.0.0.1", "::1"] + [a.split("://")[1].rsplit(":", 1)[0].strip("[]") for a in netz_adressen()[1:]]
    netze = [ipaddress.ip_network(n) for n in CA_NETZE]
    erg = []
    for ip in ips:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if any(a.version == n.version and a in n for n in netze) and ip not in erg:
            erg.append(ip)
    return erg


def _crypto():
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    except ImportError:
        return None
    return x509, hashes, serialization, ec, ExtendedKeyUsageOID, NameOID


def ca_erzeugen(zert, schl, name):
    """Plantys eigene Zertifizierungsstelle (einmal je Installation). True, wenn erzeugt."""
    c = _crypto()
    openssl = shutil.which("openssl")
    if c:
        x509, hashes, serialization, ec, _, NameOID = c
        schluessel = ec.generate_private_key(ec.SECP256R1())
        n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Planty healthcare ({name})"[:64]),
                       x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Planty healthcare")])
        jetzt = datetime.now(timezone.utc)
        erlaubt = ([x509.DNSName(d) for d in ca_dns_namen(name)]
                   + [x509.IPAddress(ipaddress.ip_network(z)) for z in CA_NETZE])
        z = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(schluessel.public_key())
             .serial_number(x509.random_serial_number()).not_valid_before(jetzt - timedelta(days=1))
             .not_valid_after(jetzt + timedelta(days=CA_TAGE))
             .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
             .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                          data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                          crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
             .add_extension(x509.NameConstraints(permitted_subtrees=erlaubt, excluded_subtrees=None), critical=True)
             .add_extension(x509.SubjectKeyIdentifier.from_public_key(schluessel.public_key()), critical=False)
             .sign(schluessel, hashes.SHA256()))
        schl.write_bytes(schluessel.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))
        zert.write_bytes(z.public_bytes(serialization.Encoding.PEM))
        return True
    if not openssl:
        return False
    with tempfile.TemporaryDirectory() as d:
        konf = Path(d) / "ca.cnf"
        erlaubt = ", ".join([f"permitted;DNS:{x}" for x in ca_dns_namen(name)]
                            + [f"permitted;IP:{ipaddress.ip_network(z).network_address}/{ipaddress.ip_network(z).netmask}"
                               for z in CA_NETZE])
        konf.write_text(
            "[req]\ndistinguished_name = dn\nx509_extensions = ext\nprompt = no\n"
            f"[dn]\nCN = Planty healthcare ({name})\nO = Planty healthcare\n"
            "[ext]\nbasicConstraints = critical, CA:TRUE, pathlen:0\nkeyUsage = critical, keyCertSign, cRLSign\n"
            f"nameConstraints = critical, {erlaubt}\nsubjectKeyIdentifier = hash\n", encoding="utf-8")
        subprocess.run([openssl, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                        "-nodes", "-keyout", str(schl), "-out", str(zert), "-days", str(CA_TAGE), "-config", str(konf)],
                       check=True, capture_output=True, timeout=60, **OHNE_FENSTER)
    return True


def tls_erzeugen(zert, schl, ca_zert, ca_schl):
    """Server-Zertifikat, unterschrieben von Plantys Zertifizierungsstelle. Nach den Regeln von Apple – sonst
    verweigert Safari auf iPhone/iPad die Verbindung: höchstens 825 Tage, Verwendungszweck „Server“, kein CA."""
    name = socket.gethostname()
    ips = tls_ips()
    c = _crypto()
    if c:
        x509, hashes, serialization, ec, ExtendedKeyUsageOID, NameOID = c
        ca = x509.load_pem_x509_certificate(ca_zert.read_bytes())
        ca_s = serialization.load_pem_private_key(ca_schl.read_bytes(), None)
        schluessel = ec.generate_private_key(ec.SECP256R1())
        n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name),
                       x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Planty healthcare")])
        jetzt = datetime.now(timezone.utc)
        z = (x509.CertificateBuilder().subject_name(n).issuer_name(ca.subject).public_key(schluessel.public_key())
             .serial_number(x509.random_serial_number()).not_valid_before(jetzt - timedelta(days=1))
             .not_valid_after(jetzt + timedelta(days=TLS_TAGE - 1))
             .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
             .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                          data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                          crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
             .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
             .add_extension(x509.SubjectKeyIdentifier.from_public_key(schluessel.public_key()), critical=False)
             .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_s.public_key()), critical=False)
             .add_extension(x509.SubjectAlternativeName(
                 [x509.DNSName(d) for d in ca_dns_namen(name)]
                 + [x509.IPAddress(ipaddress.ip_address(ip)) for ip in ips]), critical=False)
             .sign(ca_s, hashes.SHA256()))
        schl.write_bytes(schluessel.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))
        zert.write_bytes(z.public_bytes(serialization.Encoding.PEM) + ca_zert.read_bytes())
        return True
    openssl = shutil.which("openssl")
    if not openssl:
        return False
    with tempfile.TemporaryDirectory() as d:
        konf, csr = Path(d) / "planty.cnf", Path(d) / "planty.csr"
        konf.write_text(
            "[req]\ndistinguished_name = dn\nprompt = no\n"
            f"[dn]\nCN = {name}\nO = Planty healthcare\n"
            "[ext]\nbasicConstraints = critical, CA:FALSE\nkeyUsage = critical, digitalSignature\n"
            "extendedKeyUsage = serverAuth\nsubjectKeyIdentifier = hash\nauthorityKeyIdentifier = keyid\n"
            "subjectAltName = " + ", ".join([f"DNS:{x}" for x in ca_dns_namen(name)] + [f"IP:{ip}" for ip in ips])
            + "\n", encoding="utf-8")
        subprocess.run([openssl, "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                        "-nodes", "-keyout", str(schl), "-out", str(csr), "-config", str(konf)],
                       check=True, capture_output=True, timeout=60, **OHNE_FENSTER)
        subprocess.run([openssl, "x509", "-req", "-in", str(csr), "-CA", str(ca_zert), "-CAkey", str(ca_schl),
                        "-set_serial", str(secrets.randbits(120)), "-days", str(TLS_TAGE - 1), "-sha256",
                        "-extfile", str(konf), "-extensions", "ext", "-out", str(zert)],
                       check=True, capture_output=True, timeout=60, **OHNE_FENSTER)
    zert.write_bytes(zert.read_bytes() + ca_zert.read_bytes())
    return True


def ca_dateien():
    """Plantys Zertifizierungsstelle; neu, wenn sie fehlt, bald abläuft oder der Rechner anders heißt
    (sie darf nur für den eigenen Rechnernamen unterschreiben). None, wenn keine erzeugt werden kann."""
    zert, schl, info = TLS_ORDNER / "ca.pem", TLS_ORDNER / "ca-schluessel.pem", TLS_ORDNER / "ca.json"
    stand = json_lesen(info, {}) if info.exists() else {}
    try:
        bis = datetime.fromisoformat(stand.get("bis", ""))
    except ValueError:
        bis = None
    if (zert.exists() and schl.exists() and bis and stand.get("name") == socket.gethostname()
            and bis - datetime.now() > timedelta(days=TLS_TAGE)):
        return zert, schl, False
    TLS_ORDNER.mkdir(parents=True, exist_ok=True)
    neu_z, neu_s = TLS_ORDNER / ".ca.neu.pem", TLS_ORDNER / ".ca-schluessel.neu.pem"
    if not ca_erzeugen(neu_z, neu_s, socket.gethostname()):
        return None
    try:
        neu_s.chmod(0o600)
    except OSError:
        pass
    ersetzen(neu_s, schl)
    ersetzen(neu_z, zert)
    jetzt = datetime.now().replace(microsecond=0)
    json_schreiben(info, {"name": socket.gethostname(), "erstellt": jetzt.isoformat(),
                          "bis": (jetzt + timedelta(days=CA_TAGE)).isoformat()})
    melde("Eigene Zertifizierungsstelle erzeugt (daten/tls/ca.pem) – einmal auf jedem Gerät eintragen: Seite /zertifikat")
    return zert, schl, True


def pem_fingerabdruck(pem):
    """SHA-256 des ersten Zertifikats einer PEM-Datei (die Server-Datei enthält danach die Kette)."""
    ende = "-----END CERTIFICATE-----"
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem[:pem.index(ende) + len(ende)])).hexdigest()


def ca_fingerabdruck():
    zert = TLS_ORDNER / "ca.pem"
    return pem_fingerabdruck(zert.read_text()) if zert.exists() else ""


def tls_dateien():
    """Zertifikat und Schlüssel der Weboberfläche. Erzeugt sie neu, wenn sie fehlen, nach alter Art erzeugt sind,
    die Zertifizierungsstelle neu ist, sich die Adressen geändert haben oder sie bald ablaufen. None, wenn kein
    Zertifikat erzeugt werden kann (dann ohne HTTPS)."""
    zert, schl, info = TLS_ORDNER / "zertifikat.pem", TLS_ORDNER / "schluessel.pem", TLS_ORDNER / "info.json"
    ca = ca_dateien()
    if not ca:
        return (zert, schl) if zert.exists() and schl.exists() else None
    stand = json_lesen(info, {}) if info.exists() else {}
    try:
        bis = datetime.fromisoformat(stand.get("bis", ""))
    except ValueError:
        bis = None
    if (zert.exists() and schl.exists() and stand.get("version") == TLS_VERSION and bis and not ca[2]
            and stand.get("ca") == ca_fingerabdruck() and stand.get("ips") == tls_ips()
            and bis - datetime.now() > timedelta(days=TLS_ERNEUERN_TAGE)):
        return zert, schl
    neu_z, neu_s = TLS_ORDNER / ".zertifikat.neu.pem", TLS_ORDNER / ".schluessel.neu.pem"
    if not tls_erzeugen(neu_z, neu_s, ca[0], ca[1]):
        return (zert, schl) if zert.exists() and schl.exists() else None
    try:
        neu_s.chmod(0o600)
    except OSError:
        pass
    ersetzen(neu_s, schl)
    ersetzen(neu_z, zert)
    jetzt = datetime.now().replace(microsecond=0)
    json_schreiben(info, {"version": TLS_VERSION, "erstellt": jetzt.isoformat(), "ca": ca_fingerabdruck(),
                          "ips": tls_ips(), "bis": (jetzt + timedelta(days=TLS_TAGE - 1)).isoformat()})
    melde(f"Zertifikat für HTTPS erzeugt (daten/tls/, gültig {TLS_TAGE} Tage, unterschrieben von Plantys "
          f"Zertifizierungsstelle)")
    return zert, schl


def tls_kontext_laden(srv, dateien):
    kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    kontext.minimum_version = ssl.TLSVersion.TLSv1_2
    # TLS 1.2 nur mit Forward Secrecy und AEAD (kein CBC/SHA-1) – können alle Browser der letzten 10 Jahre
    kontext.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")
    kontext.load_cert_chain(*map(str, dateien))
    srv.tls_kontext = kontext                       # gilt ab der nächsten Verbindung
    TLS["an"] = True
    TLS["fingerabdruck"] = pem_fingerabdruck(dateien[0].read_text())
    TLS["ca"] = ca_fingerabdruck()


def tls_starten(srv):
    """HTTPS einschalten, falls ein Zertifikat da ist bzw. erzeugt werden kann; danach täglich prüfen, ob es bald
    abläuft (dann neues Zertifikat, ohne Neustart)."""
    try:
        dateien = tls_dateien()
        if not dateien:
            melde("WARNUNG: Kein openssl und kein Python-Paket „cryptography“ – Weboberfläche läuft UNVERSCHLÜSSELT")
            return
        tls_kontext_laden(srv, dateien)
    except Exception as e:
        melde(f"WARNUNG: HTTPS konnte nicht eingeschaltet werden ({e}) – Weboberfläche läuft UNVERSCHLÜSSELT")
        return

    def waechter():
        while True:
            time.sleep(86400)
            try:
                alt = TLS["fingerabdruck"]
                dateien = tls_dateien()
                if dateien:
                    tls_kontext_laden(srv, dateien)
                    if TLS["fingerabdruck"] != alt:
                        melde("HTTPS-Zertifikat erneuert")
            except Exception as e:
                melde(f"WARNUNG: HTTPS-Zertifikat nicht erneuert ({e})")
    threading.Thread(target=waechter, daemon=True, name="tls").start()


def http_umleiten(sock):
    """Jemand ruft http://… auf: freundlich auf https://… umleiten (gleicher Port)."""
    try:
        zeilen = sock.recv(8192).decode("latin-1", "replace").split("\r\n")
        teile = zeilen[0].split(" ")
        pfad = teile[1] if len(teile) > 1 and re.fullmatch(r"/[!-~]*", teile[1]) else "/"
        host = next((z.split(":", 1)[1].strip() for z in zeilen[1:] if z.lower().startswith("host:")), "localhost")
        if not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]{1,255}", host):
            host = "localhost"
        sock.sendall(f"HTTP/1.1 302 Found\r\nLocation: https://{host}{pfad}\r\nContent-Length: 0\r\n"
                     f"Connection: close\r\n\r\n".encode("latin-1"))
    except OSError:
        pass


def sicheres_ziel(ziel):
    """Nur Pfade auf Planty selbst (kein „//andere-seite“) – nach dem Login dorthin zurück."""
    return ziel if re.fullmatch(r"/(?![/\\])[!-~]*", ziel or "") else "/"


class PlantyServer(ThreadingHTTPServer):
    """Webserver mit HTTPS. Die Verschlüsselung wird erst im Thread der Anfrage aufgebaut (ein langsamer
    oder abgebrochener Browser hält so niemanden auf); unverschlüsselte Anfragen werden umgeleitet."""
    daemon_threads = True
    tls_kontext = None

    def __init__(self, adresse, handler):
        # „Zugriff im WLAN“: auf IPv4 UND IPv6 lauschen. Handys fragen nach <rechner>.local und bekommen oft nur
        # IPv6-Adressen – mit reinem IPv4 (0.0.0.0) liefe der Aufruf dann ins Leere.
        if adresse[0] in ("0.0.0.0", "::") and socket.has_dualstack_ipv6():
            self.address_family = socket.AF_INET6
            adresse = ("::", adresse[1])
        super().__init__(adresse, handler)
    # Unter Windows heißt SO_REUSEADDR „Port teilen“: ein zweites Programm könnte sich still danebensetzen
    allow_reuse_address = os.name != "nt"

    def handle_error(self, request, client_address):
        # abgebrochene Verbindungen (Browser schließt, Handy verliert WLAN, Zertifikatswarnung) sind normal
        fehler = sys.exc_info()[1]
        if isinstance(fehler, (ConnectionError, ssl.SSLError, TimeoutError)):
            return
        super().handle_error(request, client_address)

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)     # IPv4 kommt als ::ffff:… mit
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    # Ein Gerät im WLAN darf nicht mit Tausenden offener Verbindungen Speicher und Threads aufbrauchen
    # (wichtig auf dem Raspberry Pi). Browser brauchen höchstens ~6–10 gleichzeitig.
    MAX_VERBINDUNGEN_JE_GERAET = 48
    MAX_VERBINDUNGEN_GESAMT = 300          # auch viele Geräte (oder viele IPv4-Adressen) zusammen nicht mehr
    _verbindungen = {}
    _verbindungen_sperre = threading.Lock()

    def process_request(self, request, client_address):
        schluessel = sperr_schluessel(client_address[0])
        with self._verbindungen_sperre:
            n = self._verbindungen.get(schluessel, 0)
            if (n >= self.MAX_VERBINDUNGEN_JE_GERAET
                    or sum(self._verbindungen.values()) >= self.MAX_VERBINDUNGEN_GESAMT):
                self.shutdown_request(request)
                return
            self._verbindungen[schluessel] = n + 1
        try:
            super().process_request(request, client_address)
        except Exception:
            self._verbindung_weg(schluessel)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._verbindung_weg(sperr_schluessel(client_address[0]))

    def _verbindung_weg(self, schluessel):
        with self._verbindungen_sperre:
            n = self._verbindungen.get(schluessel, 1) - 1
            if n > 0:
                self._verbindungen[schluessel] = n
            else:
                self._verbindungen.pop(schluessel, None)

    def finish_request(self, request, client_address):
        if self.tls_kontext is None:
            return super().finish_request(request, client_address)
        request.settimeout(30)
        try:
            erstes = request.recv(1, socket.MSG_PEEK)
        except OSError:
            return
        if not erstes:
            return
        if erstes != b"\x16":                      # kein TLS-Handshake → war http://
            return http_umleiten(request)
        try:
            tls = self.tls_kontext.wrap_socket(request, server_side=True)
        except (ssl.SSLError, OSError):
            return                                 # z. B. Browser bricht wegen der Zertifikatswarnung ab
        try:
            self.RequestHandlerClass(tls, client_address, self)
        finally:
            try:
                tls.close()
            except OSError:
                pass
