from langgraph.store.memory import InMemoryStore

store = InMemoryStore()

namespace = ("memoris", "user_1")

store.put(namespace, "name", {"data":"User name is Bob"})
store.put(namespace, "likes", {"data":"User likes Python"})

memoris = store.get(namespace, "name")
print(memoris.value["data"])


memoris2 = store.search(namespace, query="User likes")
print(memoris2)

"""
每次都需要加载的用get，全程对话都要遵循的规则
"""