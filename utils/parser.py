def getCharacterFromMention(mention: str) -> str | None:
    ## Possible formats:
    # 1)
    """@elowenbot <character_name>
    <message_content>
    """
    # 2)
    """@elowenbot
    <character_name>
    <message_content>
    """

    lines: list[str] = mention.strip().split("\n")
    # Keep only non-empty content lines
    lines = [ln for ln in lines if ln.strip()]

    if len(lines) < 2:
        return None

    first_line: str = lines[0]
    if first_line.startswith("@elowenbot"):
        parts: list[str] = first_line.split(" ", 1)

        # Format 1
        if len(parts) > 1:
            character_name: str = parts[1].strip()
            return character_name if character_name else None

        # Format 2
        elif len(lines) >= 2:
            character_name = lines[1].strip()
            return character_name if character_name else None

    return None