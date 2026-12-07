"""
PromptPay QR Generator
-----------------------
Generates a Thailand PromptPay QR code (EMVCo / BOT standard) as a PNG image.
No external service needed — pure Python calculation.

Usage:
    qr_bytes = generate_payment_qr_bytes("0812345678", 499.00)
    # or
    path = save_payment_qr("0812345678", 499.00)
"""

import io
import os
import logging

logger = logging.getLogger(__name__)


# ── CRC-16/CCITT-FALSE ───────────────────────────────────────────────────────
def _crc16(data: str) -> str:
    crc = 0xFFFF
    for ch in data:
        crc ^= ord(ch) << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return f"{crc:04X}"


# ── EMVCo TLV helpers ────────────────────────────────────────────────────────
def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


# ── PromptPay Payload ────────────────────────────────────────────────────────
def build_promptpay_payload(phone: str, amount: float) -> str:
    """
    Build the raw PromptPay QR payload string per BOT / EMVCo spec.

    Args:
        phone:  Thai mobile number (any common format: '08X', '+668X', '668X')
        amount: Amount in THB (e.g. 499.00)
    """
    # Normalise phone → 10-digit local → 66XXXXXXXXX
    phone = phone.strip().replace("+66", "0").replace("-", "").replace(" ", "")
    if phone.startswith("0"):
        phone = "66" + phone[1:]
    elif not phone.startswith("66"):
        phone = "66" + phone

    # Merchant Account Information (tag 29)
    merchant_guid = "A000000677010111"
    phone_tlv     = _tlv("01", phone)
    merchant_info = _tlv("00", merchant_guid) + phone_tlv
    merchant_tag  = _tlv("29", merchant_info)

    # Amount (tag 54)
    amount_str  = f"{amount:.2f}"
    amount_tag  = _tlv("54", amount_str)

    # Build full payload (without CRC)
    payload = (
        _tlv("00", "01")          # Payload format indicator
        + _tlv("01", "12")        # Point of initiation: dynamic
        + merchant_tag
        + _tlv("53", "764")       # Transaction currency: THB (ISO 4217)
        + amount_tag
        + _tlv("58", "TH")        # Country code
        + "6304"                  # CRC tag (value appended below)
    )
    return payload + _crc16(payload)


def generate_payment_qr_bytes(phone: str, amount: float) -> bytes:
    """Return PromptPay QR as raw PNG bytes."""
    try:
        import qrcode
    except ImportError:
        raise ImportError("qrcode package not installed. Run: pip install qrcode[pil]")

    payload = build_promptpay_payload(phone, amount)
    img = qrcode.make(payload, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def save_payment_qr(phone: str, amount: float, path: str = "data/payment_qr.png") -> str:
    """Generate a PromptPay QR PNG and save it to disk. Returns the file path."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    png = generate_payment_qr_bytes(phone, amount)
    with open(path, "wb") as f:
        f.write(png)
    logger.info(f"PromptPay QR saved → {path}  (phone={phone}, amount={amount:.2f})")
    return path
