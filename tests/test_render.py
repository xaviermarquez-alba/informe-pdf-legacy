import io
from pathlib import Path

from PIL import Image as PILImage

from informe_pdf_legacy import InformePdfData, render_informe_pdf


def _png(path: Path, size=(8, 8), color=(240, 240, 240)) -> str:
    image = PILImage.new("RGB", size, color)
    image.save(path)
    return str(path)


def _sample(tmp_path: Path, html: str, **overrides) -> InformePdfData:
    values = dict(
        paciente="PACIENTE, EJEMPLO",
        servicio="TOMOGRAFÍA COMPUTADA",
        fecha_coloquial="10 de Septiembre del 2026",
        informe_numero="IN000001",
        identificacion_tipo="DNI: ",
        identificacion_numero="12345678",
        documento="DNI: 12345678",
        protocolo="CT0001",
        fecha_nacimiento="01-01-1980",
        sexo="M",
        fecha_estudio="10-09-2026",
        hora_estudio="10:30",
        fecha_estudio_continuacion="10-09-2026",
        hora_estudio_continuacion="10:30",
        nro_orden="123-R",
        modalidad_acceso="Ambulatorio",
        fecha_impresion="10-09-26 11:00",
        establecimiento="Hospital de ejemplo",
        medico_solicitante="Dr. Ejemplo",
        contenido_html=html,
        firma_nombre="Dr. Informante, Ejemplo - MP 123",
        cover_image_path=_png(tmp_path / "cover.png", color=(220, 220, 255)),
        body_image_path=_png(tmp_path / "body.png", color=(255, 255, 255)),
        firma_image_path=_png(tmp_path / "firma.png", size=(40, 20), color=(10, 10, 10)),
        codigos=["CT01 - Estudio de ejemplo"],
    )
    values.update(overrides)
    return InformePdfData(**values)


def test_render_returns_pdf_bytes(tmp_path):
    buffer = render_informe_pdf(_sample(tmp_path, "<p>Hallazgo de ejemplo.</p>"))
    payload = buffer.getvalue()
    assert payload.startswith(b"%PDF")
    assert len(payload) > 1000


def test_render_supports_resident_name_and_signature_image(tmp_path):
    data = _sample(
        tmp_path,
        "<p>Hallazgo de ejemplo.</p>",
        firma_residente_nombre="Dra. Residente, Ejemplo - MP 456",
        firma_residente_image_path=_png(
            tmp_path / "firma-residente.png",
            size=(40, 20),
            color=(20, 20, 20),
        ),
    )

    payload = render_informe_pdf(data).getvalue()

    assert payload.startswith(b"%PDF")
    assert len(payload) > 1000


def test_long_content_produces_continuation_pages(tmp_path):
    paragraphs = "".join(f"<p>Linea de informe numero {i:03d} con texto de relleno.</p>" for i in range(80))
    buffer = render_informe_pdf(_sample(tmp_path, paragraphs))
    payload = buffer.getvalue()
    assert payload.startswith(b"%PDF")
    page_count = payload.count(b"/Type /Page") + payload.count(b"/Type/Page")
    assert page_count >= 3


def test_signature_cargo_defaults_and_custom_values(tmp_path):
    from unittest.mock import Mock
    from informe_pdf_legacy.render import _draw_signature_text

    for cargo, expected in [("", "Diagnóstico por Imágenes"), ("Esp.", "Esp. Diagnóstico por Imágenes")]:
        canvas = Mock()
        data = _sample(tmp_path, "", firma_cargo=cargo)
        _draw_signature_text(canvas, data, 90)
        assert canvas.drawString.call_args.args[2] == expected
    assert _sample(tmp_path, "").firma_cargo == ""


def test_signature_image_keeps_its_proportions(tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    from informe_pdf_legacy.render import FIRMA_SIZE, _draw_signature_image

    drawn = []

    class RecordingCanvas(Canvas):
        def drawImage(self, image, x, y, width=None, height=None, **kwargs):
            drawn.append((image.getSize(), (width, height), kwargs))
            return super().drawImage(image, x, y, width, height, **kwargs)

    portrait = _png(tmp_path / "firma-alta.png", size=(95, 250), color=(10, 10, 10))
    _draw_signature_image(RecordingCanvas(io.BytesIO()), portrait, 350, 100)

    assert drawn == [((95, 250), FIRMA_SIZE, {"mask": "auto", "preserveAspectRatio": True, "anchor": "s"})]


def test_body_lines_never_run_past_the_page():
    from reportlab.pdfbase.pdfmetrics import stringWidth

    from informe_pdf_legacy.render import BODY_FONT, BODY_TEXT_WIDTH, _html_to_lines

    capitals = "EL INFORME PERTENECE AL PACIENTE EJEMPLO EJEMPLO EJEMPLO. ESTAN CARGADAS IMAGENES CON OTRO NOMBRE."
    lines = _html_to_lines(f"<p>{capitals}</p><p>{'W' * 200}</p>")
    assert all(stringWidth(line, *BODY_FONT) <= BODY_TEXT_WIDTH for line in lines)
    assert "".join(lines).replace(" ", "") == (capitals + "W" * 200).replace(" ", "")


def test_narrow_text_keeps_the_90_character_wrap():
    from informe_pdf_legacy.render import _html_to_lines

    text = "Se efectuó tomografía computada multi-slice de cerebro sin contraste, mediante una adquisición volumétrica."
    assert _html_to_lines(f"<p>{text}</p>")[:2] == [
        "Se efectuó tomografía computada multi-slice de cerebro sin contraste, mediante una",
        "adquisición volumétrica.",
    ]
