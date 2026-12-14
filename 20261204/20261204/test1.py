#store

from langgraph.store.memory import InMemoryStore 



store = InMemoryStore()


namespace = ("memories", "user_1")


store.put(namespace, "name", {"data": "User name is Bob"})
store.put(namespace, "likes", {"data": "User likes Python"})


memories = store.get(namespace, "name")
print(memories.value["data"])


memories2 = store.search(namespace, query="user name")

print(memories)