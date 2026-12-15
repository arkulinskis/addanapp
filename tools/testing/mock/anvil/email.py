"""anvil.email for the tests: send() appends to OUTBOX (the dev server shows it at GET /outbox)."""
OUTBOX = []


class SendFailure(Exception):
    pass


def send(**kw):
    for k in ("to", "subject"):
        if not kw.get(k):
            raise ValueError("email needs %s" % k)
    if not (kw.get("text") or kw.get("html")):
        raise ValueError("email needs text or html")
    OUTBOX.append(kw)
    return SendReport("<sent-%d@mock.anvil>" % len(OUTBOX))


# ---- receiving (Addanapp Mail, 2026-12-15): @handle_message registers the handler; tests build a Message by hand.
HANDLERS = []


class DeliveryFailure(Exception):
    def __init__(self, message=None, smtp_code=554):
        Exception.__init__(self, message)
        self.smtp_code = smtp_code


class SendReport(object):
    def __init__(self, message_id):
        self.message_id = message_id


class Address(object):
    def __init__(self, address, name=""):
        self.address, self.name, self.raw_value = address, name, ("%s <%s>" % (name, address)) if name else address


class _Obj(object):
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Message(object):
    """A stand-in for anvil.email.Message: Message(from_addr, to, subject, text, html, headers, attachments, dkim)."""

    def __init__(self, from_addr, to, subject=None, text=None, html=None, headers=None, attachments=None, dkim=True,
                 from_name="", cc=None, recipient=None):
        self.headers = list((headers or {}).items())
        self.subject, self.text, self.html, self.attachments = subject, text, html, list(attachments or [])
        self.inline_attachments = {}
        self.envelope = _Obj(from_address=from_addr, recipient=recipient or to)
        self.dkim = _Obj(valid_from_sender=dkim, domains=[from_addr.split("@")[-1]] if dkim else [])
        self.addressees = _Obj(from_address=Address(from_addr, from_name), to_addresses=[Address(to)],
                               cc_addresses=[Address(c) for c in (cc or [])])

    def get_header(self, name, default=None):
        for k, v in self.headers:
            if k.lower() == name.lower():
                return v
        return default

    def list_header(self, name):
        return [v for k, v in self.headers if k.lower() == name.lower()]


def handle_message(fn=None, require_dkim=False):
    if fn is None:
        return lambda f: handle_message(f, require_dkim)
    HANDLERS.append(fn)
    return fn


def deliver(msg):
    """What Anvil does when an email arrives: run every registered handler."""
    for h in HANDLERS:
        h(msg)
