"""The shape of a Lucid reply: which fields it has and their types. Never the values.

Each field gets a key made of field numbers ("GetUserVehicles:1/3/31/2"), so a field keeps
the same key when a newer python-lucidmotors starts naming it, and a display name made of
the library's names where it has them ("user_vehicle_data[].state.#31.#2").
"""

from google.protobuf import descriptor, unknown_fields

TYPE_NAMES = {getattr(descriptor.FieldDescriptor, n): n[5:].lower()
              for n in dir(descriptor.FieldDescriptor) if n.startswith("TYPE_")}
WIRE = {0: "varint", 1: "fixed64", 2: "length-delimited", 5: "fixed32", 3: "group", 4: "group"}


def _varint(data, i):
    shift = result = 0
    while True:
        if i >= len(data):
            raise ValueError("truncated")
        byte = data[i]
        i += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, i
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def _looks_like_text(raw):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return all(ch.isprintable() or ch in "\t\n\r" for ch in text)


def _raw_fields(raw):
    """Raw protobuf bytes -> [(number, wire, payload_or_None)]; raises ValueError if it isn't a message."""
    out, i = [], 0
    while i < len(raw):
        key, i = _varint(raw, i)
        number, wire = key >> 3, key & 7
        if number == 0 or number > 536870911:
            raise ValueError("bad field number")
        payload = None
        if wire == 0:
            _, i = _varint(raw, i)
        elif wire == 1:
            i += 8
        elif wire == 5:
            i += 4
        elif wire == 2:
            length, i = _varint(raw, i)
            payload = raw[i:i + length]
            i += length
        else:
            raise ValueError("wire type")
        if i > len(raw):
            raise ValueError("truncated")
        out.append((number, wire, payload))
    return out


def _unknown(number, wire, payload, key, name, out):
    """A field the library doesn't define. Length-delimited ones are opened if they hold a message."""
    kind = "unknown " + WIRE.get(wire, "?")
    child = None
    if wire == 2 and payload and not _looks_like_text(bytes(payload)):
        try:
            child = _raw_fields(bytes(payload))
        except (ValueError, IndexError):
            child = None
    out.setdefault(key, {"name": name, "kind": kind, "unknown": True})
    for n, w, p in child or []:
        _unknown(n, w, p, f"{key}/{n}", f"{name}.#{n}", out)


def _walk(msg, key, name, out, enums):
    for fd, value in msg.ListFields():
        k, n = f"{key}/{fd.number}", (f"{name}.{fd.name}" if name else fd.name)
        repeated = getattr(fd, "is_repeated", None)
        if repeated is None:
            repeated = fd.label == descriptor.FieldDescriptor.LABEL_REPEATED
        is_map = fd.message_type is not None and fd.message_type.GetOptions().map_entry
        if is_map:
            out.setdefault(k, {"name": n + "{}", "kind": "map", "unknown": False})
            value_fd = fd.message_type.fields_by_name["value"]
            if value_fd.message_type is not None:
                for item in value.values():
                    _walk(item, f"{k}/2", n + "{}", out, enums)
            continue
        if fd.type == descriptor.FieldDescriptor.TYPE_MESSAGE:
            out.setdefault(k, {"name": n + ("[]" if repeated else ""), "kind": "message", "unknown": False})
            for item in (value if repeated else [value]):
                _walk(item, k, n + ("[]" if repeated else ""), out, enums)
            continue
        kind = TYPE_NAMES.get(fd.type, "?")
        if fd.type == descriptor.FieldDescriptor.TYPE_ENUM:
            kind = "enum " + fd.enum_type.name
            for v in (value if repeated else [value]):
                if v not in fd.enum_type.values_by_number:
                    enums.setdefault(k, {"name": n, "enum": fd.enum_type.name, "values": set()})["values"].add(int(v))
        out.setdefault(k, {"name": n + ("[]" if repeated else ""), "kind": kind, "unknown": False})
    try:
        extra = list(unknown_fields.UnknownFieldSet(msg))
    except Exception:
        extra = []
    for uf in extra:
        payload = uf.data if uf.wire_type == 2 else None
        _unknown(uf.field_number, uf.wire_type, payload, f"{key}/{uf.field_number}",
                 f"{name}.#{uf.field_number}" if name else f"#{uf.field_number}", out)


def shape(call, msg):
    """({key: {"name", "kind", "unknown"}}, {key: {"name", "enum", "values": {numbers the library doesn't know}}})."""
    out, enums = {}, {}
    _walk(msg, call + ":", "", out, enums)
    return out, enums
