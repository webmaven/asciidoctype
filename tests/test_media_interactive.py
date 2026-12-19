from asciidoctrine import WorkspaceCatalog, parse
from asciidoctrine.nodes import Collapsible, Paragraph, Text

from asciidoctype import AsciiDoctypeRenderer


def test_render_audio_and_video_html5():
    text = """
audio::sound.mp3[]

video::clip.mp4[]
"""
    catalog = WorkspaceCatalog()
    doc = parse(text, catalog=catalog, current_file_id="test.adoc")

    renderer = AsciiDoctypeRenderer(target_format="html5")
    output = renderer.render(doc)

    assert '<div class="audioblock">' in output
    assert '<audio src="sound.mp3" controls="controls">' in output
    assert '<div class="videoblock">' in output
    assert '<video src="clip.mp4" controls="controls">' in output


def test_render_collapsible_xhtml():
    renderer = AsciiDoctypeRenderer(target_format="xhtml")
    node = Collapsible(
        title="Details Title",
        blocks=[Paragraph([Text("Collapsible content text.")])],
    )
    output = renderer.render(node)

    assert '<details class="collapsible">' in output
    assert "<summary" in output
    assert "Details Title" in output
    assert "<p>Collapsible content text.</p>" in output
