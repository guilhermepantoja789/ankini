from __future__ import annotations

from typing import Any

import httpx

ALLOWED_ACTIONS = frozenset(
    {
        "addNote",
        "addNotes",
        "addTags",
        "answerCards",
        "apiReflect",
        "areDue",
        "areSuspended",
        "canAddNotes",
        "canAddNotesWithErrorDetail",
        "cardReviews",
        "cardsInfo",
        "cardsModTime",
        "cardsToNotes",
        "changeDeck",
        "createDeck",
        "deckNames",
        "deckNamesAndIds",
        "deleteNotes",
        "findCards",
        "findNotes",
        "forgetCards",
        "getCollection",
        "getCollectionStatsHTML",
        "getDeckConfig",
        "getDeckStats",
        "getLatestReviewID",
        "getMediaFilesNames",
        "getNumCardsReviewedToday",
        "getReviewsOfCards",
        "getTags",
        "getVersion",
        "modelFieldNames",
        "modelFieldsOnTemplates",
        "modelNames",
        "modelNamesAndIds",
        "notesInfo",
        "notesModTime",
        "relearnCards",
        "removeTags",
        "replaceTags",
        "replaceTagsIn",
        "requestPermission",
        "retrieveMediaFile",
        "saveDeckConfig",
        "setEaseFactors",
        "setSpecificValueOfCard",
        "storeMediaFile",
        "suspend",
        "sync",
        "unsuspend",
        "updateNote",
        "updateNoteFields",
        "updateNoteModel",
        "updateNoteTags",
        "version",
    }
)


class AnkiError(Exception):
    pass


class AnkiClient:
    def __init__(self, url: str, api_key: str | None = None, timeout: float = 30.0) -> None:
        self.url = url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    async def invoke(self, action: str, timeout: float | None = None, **params: Any) -> Any:
        payload: dict[str, Any] = {"action": action, "version": 6, "params": params}
        if self.api_key:
            payload["key"] = self.api_key
        wait = timeout if timeout is not None else (120.0 if action == "sync" else self.timeout)
        try:
            async with httpx.AsyncClient(timeout=wait) as client:
                response = await client.post(self.url, json=payload)
                response.raise_for_status()
                body = response.json()
        except httpx.ConnectError as exc:
            raise AnkiError(
                f"Anki não está acessível em {self.url}. "
                "No Docker, espere o container `anki` ficar healthy; "
                "fora dele, abra o Anki com AnkiConnect na porta 8765."
            ) from exc
        except httpx.TimeoutException as exc:
            raise AnkiError(f"Timeout ao falar com o Anki em {self.url}.") from exc
        except httpx.HTTPError as exc:
            raise AnkiError(f"Falha HTTP ao falar com o Anki: {exc}") from exc

        if not isinstance(body, dict) or "error" not in body or "result" not in body:
            raise AnkiError("Resposta inesperada do AnkiConnect.")
        if body["error"] is not None:
            raise AnkiError(str(body["error"]))
        return body["result"]

    async def notes_by_query(self, query: str, limit: int = 50) -> list[Any]:
        limit = max(1, min(limit, 200))
        try:
            notes = await self.invoke("notesInfo", query=query)
            if isinstance(notes, list):
                return notes[:limit]
        except AnkiError:
            pass
        ids = await self.invoke("findNotes", query=query)
        if not isinstance(ids, list) or not ids:
            return []
        notes = await self.invoke("notesInfo", notes=ids[:limit])
        return notes if isinstance(notes, list) else []

    async def sync(self) -> Any:
        return await self.invoke("sync", timeout=max(self.timeout, 120.0))

    async def ping(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                raw = await client.get(self.url)
                banner = raw.text.strip()
        except httpx.HTTPError:
            banner = ""

        permission: dict[str, Any] | None = None
        versions: dict[str, Any] | None = None
        error: str | None = None
        try:
            versions = {"api": await self.invoke("version")}
            try:
                versions = await self.invoke("getVersion")
            except AnkiError:
                pass
            try:
                permission = await self.invoke("requestPermission")
            except AnkiError:
                permission = None
        except AnkiError as exc:
            error = str(exc)

        return {
            "ok": error is None,
            "banner": banner,
            "is_anki_connect_plus": "Anki Connect Plus" in banner,
            "permission": permission,
            "versions": versions,
            "error": error,
            "url": self.url,
        }
