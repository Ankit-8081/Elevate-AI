from typing import Dict, List

class MemoryStore:
    def __init__(self):
        self.store: Dict[str, List[dict]] = {}

    def get(self, session_id: str):
        return self.store.get(session_id, [])

    def set(self, session_id: str, messages: List[dict]):
        self.store[session_id] = messages

memory_store = MemoryStore()