from __future__ import annotations

from typing import Any

from ankini.anki import ALLOWED_ACTIONS, AnkiClient, AnkiError

_INSTRUCTIONS = """
You are connected to Ankini, a bridge to Anki via AnkiConnect (headless container or Anki Desktop).

Rules:
- Notes hold content (Front/Back). Cards are the reviewable items generated from notes.
- Before adding cards, search existing notes in the target deck to avoid duplicates.
- Prefer the Basic model: fields Front and Back.
- Create atomic cards: one idea per note, self-contained questions, short answers, same language as the source material.
- Use tags such as ankini plus a topic or chapter tag.
- Destructive actions (delete_notes, anki_invoke with delete*) require the user to confirm.
- If Anki is unreachable, say the Anki/AnkiConnect container (or Anki Desktop) is down and retry.
- Do not invent note IDs. Search first.
""".strip()


def _fail(exc: AnkiError) -> dict[str, Any]:
    return {"ok": False, "error": str(exc)}


def _ok(result: Any) -> dict[str, Any]:
    return {"ok": True, "result": result}


def _simplify_note(note: dict[str, Any]) -> dict[str, Any]:
    fields = note.get("fields") or {}
    flat = {name: (meta.get("value") if isinstance(meta, dict) else meta) for name, meta in fields.items()}
    return {
        "noteId": note.get("noteId"),
        "modelName": note.get("modelName"),
        "tags": note.get("tags") or [],
        "fields": flat,
        "cards": note.get("cards") or [],
    }


def register_tools(mcp, anki: AnkiClient) -> None:
    async def _sync_best_effort() -> None:
        try:
            await anki.sync()
        except AnkiError:
            pass

    @mcp.tool
    async def anki_status() -> dict[str, Any]:
        """Check whether AnkiConnect is reachable and return versions."""
        ping = await anki.ping()
        if not ping["ok"]:
            return ping
        try:
            decks = await anki.invoke("deckNames")
            ping["deck_count"] = len(decks) if isinstance(decks, list) else None
        except AnkiError:
            ping["deck_count"] = None
        return ping

    @mcp.tool
    async def anki_list_decks() -> dict[str, Any]:
        """List all Anki deck names."""
        try:
            return _ok(await anki.invoke("deckNames"))
        except AnkiError as exc:
            return _fail(exc)

    @mcp.tool
    async def anki_create_deck(name: str) -> dict[str, Any]:
        """Create a deck (and parent decks if the name uses ::). Returns the deck id."""
        try:
            return _ok(await anki.invoke("createDeck", deck=name))
        except AnkiError as exc:
            return _fail(exc)

    @mcp.tool
    async def anki_collection_overview() -> dict[str, Any]:
        """High-level view of the Anki collection: counts, deck names, models, tags. Not the raw dump."""
        try:
            raw = await anki.invoke("getCollection")
        except AnkiError as exc:
            return _fail(exc)
        if not isinstance(raw, dict):
            return _ok(raw)
        decks = raw.get("decks") or []
        models = raw.get("models") or []
        deck_items = decks.values() if isinstance(decks, dict) else decks
        model_items = models.values() if isinstance(models, dict) else models
        deck_names = [d.get("name") for d in deck_items if isinstance(d, dict) and "name" in d]
        if not deck_names:
            try:
                deck_names = await anki.invoke("deckNames")
            except AnkiError:
                deck_names = []
        model_names = [m.get("name") for m in model_items if isinstance(m, dict) and "name" in m]
        return _ok(
            {
                "created": raw.get("created"),
                "modified": raw.get("modified"),
                "lastSync": raw.get("lastSync"),
                "noteCount": raw.get("noteCount"),
                "cardCount": raw.get("cardCount"),
                "decks": deck_names,
                "models": model_names,
                "tags": raw.get("tags") or [],
            }
        )

    @mcp.tool
    async def anki_search_notes(query: str, limit: int = 50) -> dict[str, Any]:
        """Search notes with Anki query syntax (e.g. 'deck:Medicina tag:cap4', 'front:mitose'). Returns simplified notes."""
        try:
            notes = await anki.notes_by_query(query, limit=limit)
        except AnkiError as exc:
            return _fail(exc)
        return _ok(
            {
                "count": len(notes),
                "returned": len(notes),
                "notes": [_simplify_note(n) for n in notes if isinstance(n, dict)],
            }
        )

    @mcp.tool
    async def anki_cards_info(card_ids: list[int]) -> dict[str, Any]:
        """Get scheduling info for specific card IDs (due, interval, ease, queue)."""
        if not card_ids:
            return _ok([])
        try:
            return _ok(await anki.invoke("cardsInfo", cards=card_ids[:200]))
        except AnkiError as exc:
            return _fail(exc)

    @mcp.tool
    async def anki_add_notes(
        deck: str,
        notes: list[dict[str, Any]],
        model: str = "Basic",
        extra_tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Add Basic (or other) notes. Each note needs 'front' and 'back', optional 'tags'."""
        if not notes:
            return {"ok": False, "error": "Nenhuma nota para adicionar."}
        payload = []
        base_tags = extra_tags or []
        for note in notes:
            front = note.get("front") or note.get("Front")
            back = note.get("back") or note.get("Back")
            if not front or not back:
                return {"ok": False, "error": "Cada nota precisa de front e back."}
            tags = list(note.get("tags") or [])
            for tag in base_tags:
                if tag not in tags:
                    tags.append(tag)
            if "ankini" not in tags:
                tags.append("ankini")
            payload.append(
                {
                    "deckName": deck,
                    "modelName": model,
                    "fields": {"Front": str(front), "Back": str(back)},
                    "tags": tags,
                    "options": {"allowDuplicate": False, "duplicateScope": "deck"},
                }
            )
        try:
            await anki.invoke("createDeck", deck=deck)
            ids = await anki.invoke("addNotes", notes=payload)
        except AnkiError as exc:
            return _fail(exc)
        await _sync_best_effort()
        created = [i for i in ids or [] if i]
        skipped = sum(1 for i in ids or [] if not i)
        return _ok({"note_ids": created, "created": len(created), "skipped_duplicates": skipped})

    @mcp.tool
    async def anki_update_note(
        note_id: int,
        front: str | None = None,
        back: str | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Update Front/Back and/or replace tags on an existing note. Close the note in the Anki browser first."""
        note: dict[str, Any] = {"id": note_id}
        fields: dict[str, str] = {}
        if front is not None:
            fields["Front"] = front
        if back is not None:
            fields["Back"] = back
        if fields:
            note["fields"] = fields
        if tags is not None:
            note["tags"] = tags
        if "fields" not in note and "tags" not in note:
            return {"ok": False, "error": "Informe front, back e/ou tags."}
        try:
            await anki.invoke("updateNote", note=note)
            await _sync_best_effort()
            return _ok({"noteId": note_id})
        except AnkiError as exc:
            return _fail(exc)

    @mcp.tool
    async def anki_delete_notes(note_ids: list[int]) -> dict[str, Any]:
        """Permanently delete notes (and their cards) by ID. Confirm with the user first."""
        if not note_ids:
            return {"ok": False, "error": "Nenhum note_id."}
        try:
            await anki.invoke("deleteNotes", notes=note_ids)
            await _sync_best_effort()
            return _ok({"deleted": note_ids})
        except AnkiError as exc:
            return _fail(exc)

    @mcp.tool
    async def anki_set_tags(
        note_ids: list[int],
        add: list[str] | None = None,
        remove: list[str] | None = None,
    ) -> dict[str, Any]:
        """Add and/or remove tags on notes. Tags are space-separated in Anki."""
        if not note_ids:
            return {"ok": False, "error": "Nenhum note_id."}
        try:
            if add:
                await anki.invoke("addTags", notes=note_ids, tags=" ".join(add))
            if remove:
                await anki.invoke("removeTags", notes=note_ids, tags=" ".join(remove))
            await _sync_best_effort()
            return _ok({"note_ids": note_ids, "added": add or [], "removed": remove or []})
        except AnkiError as exc:
            return _fail(exc)

    @mcp.tool
    async def anki_reviews_today() -> dict[str, Any]:
        """How many cards were reviewed today."""
        try:
            return _ok({"count": await anki.invoke("getNumCardsReviewedToday")})
        except AnkiError as exc:
            return _fail(exc)

    @mcp.tool
    async def anki_sync() -> dict[str, Any]:
        """Sync the collection with AnkiWeb now."""
        try:
            return _ok(await anki.sync())
        except AnkiError as exc:
            return _fail(exc)

    @mcp.tool
    async def anki_invoke(action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call a specific AnkiConnect action. Restricted allowlist (no GUI). Use curated tools first."""
        if action not in ALLOWED_ACTIONS:
            return {
                "ok": False,
                "error": f"Action '{action}' não é permitida. Permitidas: {sorted(ALLOWED_ACTIONS)}",
            }
        try:
            return _ok(await anki.invoke(action, **(params or {})))
        except AnkiError as exc:
            return _fail(exc)
