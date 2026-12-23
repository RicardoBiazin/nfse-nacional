"""HTTPS do servidor: AC local + certificado do site assinado por ela."""
import ssl
import sys
import threading
from pathlib import Path

import pytest
from cryptography import x509

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import servidor  # noqa: E402


def test_cadeia_valida_e_servidor_tls(tmp_path):
    crt, key = servidor.certificado_https(tmp_path)
    ca = tmp_path / "ca.crt"
    certs = x509.load_pem_x509_certificates(crt.read_bytes())
    assert len(certs) == 2                                    # site + AC
    site, ac = certs
    assert site.issuer == ac.subject
    assert ac.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    assert not site.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    # handshake real com verificação estrita de cadeia e nome (como o navegador faz)
    srv = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    srv.load_cert_chain(crt, key)
    cli = ssl.create_default_context(cafile=str(ca))
    import socket
    l = socket.socket(); l.bind(("127.0.0.1", 0)); l.listen(1)
    porta = l.getsockname()[1]

    def aceitar():
        c, _ = l.accept()
        try:
            srv.wrap_socket(c, server_side=True).close()
        except OSError:                                   # inclui ssl.SSLError; o cliente já conferiu
            pass
    th = threading.Thread(target=aceitar, daemon=True); th.start()
    with socket.create_connection(("127.0.0.1", porta)) as s:
        with cli.wrap_socket(s, server_hostname=socket.gethostname()) as t:
            assert t.version().startswith("TLS")
    l.close()


def test_substitui_autoassinado_antigo_e_mantem_ac(tmp_path):
    crt, _ = servidor.certificado_https(tmp_path)
    ac_antes = (tmp_path / "ca.crt").read_bytes()
    # certificado antigo (autoassinado, sem AC) é trocado na próxima partida
    antigo = x509.load_pem_x509_certificates(crt.read_bytes())[1]   # qualquer cert que não seja da AC atual... usa a própria AC
    crt.write_bytes(b"lixo")
    servidor.certificado_https(tmp_path)
    assert x509.load_pem_x509_certificates(crt.read_bytes())[0].issuer == antigo.subject
    assert (tmp_path / "ca.crt").read_bytes() == ac_antes      # AC preservada: PCs continuam confiando


def test_renova_quando_ip_muda(tmp_path, monkeypatch):
    crt, _ = servidor.certificado_https(tmp_path)
    serie = x509.load_pem_x509_certificates(crt.read_bytes())[0].serial_number
    assert not servidor._precisa_renovar(crt, tmp_path / "ca.crt")
    nomes, ips = servidor._nomes_e_ips()
    monkeypatch.setattr(servidor, "_nomes_e_ips", lambda: (nomes, ips | {"10.99.99.99"}))
    assert servidor._precisa_renovar(crt, tmp_path / "ca.crt")
    servidor.certificado_https(tmp_path)
    novo = x509.load_pem_x509_certificates(crt.read_bytes())[0]
    assert novo.serial_number != serie
    san = novo.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "10.99.99.99" in {str(i) for i in san.get_values_for_type(x509.IPAddress)}


def test_rota_publica_da_ac(tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from nfse_nacional import cofre, dpapi
    from nfse_nacional.banco import Banco
    from nfse_nacional.web.app import criar_app
    if not dpapi.disponivel():
        pytest.skip("DPAPI")
    servidor.certificado_https(tmp_path / "https")
    b = Banco(tmp_path / "w.db")
    try:
        c = TestClient(criar_app(b, ca_crt=tmp_path / "https" / "ca.crt"))
        r = c.get("/ca.crt")                                     # sem login: certificado público
        assert r.status_code == 200 and b"BEGIN CERTIFICATE" in r.content
        assert b"PRIVATE KEY" not in r.content
    finally:
        cofre.usar_keyring()
        b.fechar()


def test_ac_so_vale_para_a_rede_interna(tmp_path):
    crt, _ = servidor.certificado_https(tmp_path)
    ac = x509.load_pem_x509_certificates(crt.read_bytes())[1]
    limites = ac.extensions.get_extension_for_class(x509.NameConstraints)
    assert limites.critical
    nomes = {n.value for n in limites.value.permitted_subtrees if isinstance(n, x509.DNSName)}
    assert nomes == {n.lower() for n in servidor._nomes_e_ips()[0]}
    redes = {str(n.value) for n in limites.value.permitted_subtrees if isinstance(n, x509.IPAddress)}
    assert "0.0.0.0/0" not in redes and "192.168.0.0/16" in redes


def test_chave_da_ac_antiga_e_cifrada_sem_trocar_a_ac(tmp_path):
    """Até a 0.9.10 a chave ficava aberta em ca.key; os PCs já confiam na AC, que não pode mudar."""
    from cryptography.hazmat.primitives import serialization
    from nfse_nacional import dpapi
    if not dpapi.disponivel():
        pytest.skip("DPAPI")
    servidor.certificado_https(tmp_path)
    assert not (tmp_path / "ca.key").exists()
    pem, ac = dpapi.decifrar((tmp_path / "ca.key.dpapi").read_bytes()), (tmp_path / "ca.crt").read_bytes()
    assert b"PRIVATE KEY" in pem and b"PRIVATE KEY" not in (tmp_path / "ca.key.dpapi").read_bytes()
    (tmp_path / "ca.key.dpapi").unlink(); (tmp_path / "ca.key").write_bytes(pem)      # pasta da 0.9.10
    (tmp_path / "servidor.crt").unlink()
    servidor.certificado_https(tmp_path)
    assert (tmp_path / "ca.crt").read_bytes() == ac and not (tmp_path / "ca.key").exists()
    assert serialization.load_pem_private_key(dpapi.decifrar((tmp_path / "ca.key.dpapi").read_bytes()), None)


def test_confiar_sem_ac_nao_cria_uma(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(servidor.subprocess, "run", lambda *a, **k: pytest.fail("não pode instalar nada"))
    assert servidor.confiar_neste_pc(tmp_path) == 1
    assert not list(tmp_path.iterdir()) and "opção 1 ou 3" in capsys.readouterr().out


def test_tarefa_agendada_sem_limite_de_72_horas():
    from lxml import etree
    raiz = etree.fromstring(servidor.xml_da_tarefa(8443).encode("utf-16"))
    campo = lambda n: raiz.findtext(f".//{{*}}{n}")  # noqa: E731
    assert campo("ExecutionTimeLimit") == "PT0S"
    assert campo("DisallowStartIfOnBatteries") == campo("StopIfGoingOnBatteries") == "false"
    assert campo("UserId") == "S-1-5-18" and campo("Arguments").endswith("rodar --porta 8443")


def test_sincronizacao_automatica_pula_a_empresa_de_teste(tmp_path, monkeypatch):
    from nfse_nacional import cofre, demo, servico
    from nfse_nacional.banco import Banco, Empresa
    b = Banco(tmp_path / "s.db")
    b.salvar_empresa(Empresa(cnpj="11222333000181", razao="A"))
    b.salvar_empresa(Empresa(cnpj=demo.CNPJ_TESTE, razao="T"))
    feitas = []

    class Falso:
        falhas = []

        def __init__(self, _b, e, *_a, **_k): self.e = e
        def sincronizar(self): feitas.append(self.e.cnpj); return 0
    monkeypatch.setattr(servico, "Emissor", Falso)
    monkeypatch.setattr(cofre, "certificado_ativo", lambda *_a: None)
    servidor.sincronizar_todas(b)
    b.fechar()
    assert feitas == ["11222333000181"]
