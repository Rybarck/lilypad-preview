"""Explicit user commands for local Atlas organization; never parse sources."""
from __future__ import annotations

import re


def execute_folder_command(message: str, store: object, project: str, documents: list) -> str | None:
    """Handle an explicitly addressed create/move command from the user only."""
    if not isinstance(message, str):
        return None
    text = message.strip()
    create = re.fullmatch(r'(?:crie|criar|cria)\s+(?:uma\s+)?pasta\s+["“]?([^"”\n]{1,100})["”]?[.!]?', text, re.I)
    move = re.fullmatch(r'(?:mova|mover|mude)\s+(?:o\s+)?(?:arquivo|documento)\s+["“]?([^"”\n]{1,200})["”]?\s+para\s+(?:a\s+)?pasta\s+["“]?([^"”\n]{1,100})["”]?[.!]?', text, re.I)
    if not create and not move:
        return None
    if store is None:
        raise ValueError("Pastas exigem persistência configurada.")
    def clean(value: str) -> str:
        return value.strip().rstrip(".! ").strip().strip('"“”').strip()
    if create:
        folder = store.create_folder(project, clean(create.group(1)))
        return f'Pasta "{folder["name"]}" criada no Atlas.'
    name, folder_name = clean(move.group(1)), clean(move.group(2))
    matching_docs = [doc for doc in documents if doc.name.casefold() == name.casefold()]
    matching_folders = [folder for folder in store.folder_state(project)["folders"] if folder["name"].casefold() == folder_name.casefold()]
    if len(matching_docs) != 1 or len(matching_folders) != 1:
        raise ValueError("Documento ou pasta ausente ou ambíguo; use nomes exatos.")
    store.move_document(project, matching_docs[0].node_id, matching_folders[0]["id"])
    return f'Documento "{matching_docs[0].name}" organizado na pasta "{matching_folders[0]["name"]}" do Atlas.'
