from anvil import *
import anvil.media

from ._anvil_designer import MailFileTemplate
from ... import ui
from ...i18n import tp


def size_text(n):
    n = n or 0
    if n >= 1024 * 1024:
        return '%.1f MB' % (n / 1048576.0)
    return '%d kB' % max(1, round(n / 1024.0))


class MailFile(MailFileTemplate):
    """An email attachment: a button that downloads it. item = {id, name, size, type}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.file_button.text = '%s · %s' % (self.item['name'], size_text(self.item['size']))
        self.file_button.tooltip = tp('Download')

    @handle("file_button", "click")
    def file_button_click(self, **event_args):
        media = ui.call('mail_file', self.item['id'])
        if media is not ui.FAIL and media is not None:
            anvil.media.download(media)
