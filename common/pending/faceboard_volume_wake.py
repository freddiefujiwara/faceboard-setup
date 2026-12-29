"""Decide whether an existing volume handler may wake idle Muse."""


def wakeable(overlay):
    """Only the enabled microphone icon is the idle wake control."""
    if not isinstance(overlay, dict):
        return False
    buttons = overlay.get("buttons")
    if not isinstance(buttons, list) or not all(isinstance(b, dict) for b in buttons):
        return False
    microphone = [b for b in buttons if b.get("id") == "microphone"]
    if len(microphone) != 1:
        return False
    button = microphone[0]
    return button.get("icon") == "microphone" and button.get("enabled") is True
