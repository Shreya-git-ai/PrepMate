import chromadb
from chromadb.utils import embedding_functions
ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-V2")
c = chromadb.PersistentClient(path="./vectorstore").get_or_create_collection(name="prepmate", embedding_function=ef)
print("collection metadata:", c.metadata)
print("total chunks:", c.count())
peek = c.peek(3)
for m, d in zip(peek["metadatas"], peek["documents"]):
    print("META:", m, "| TEXT LEN:", len(d), "| TEXT START:", d[:80].replace("\n", " "))
for q in ["certificate is awarded to?", "hi"]:
    r = c.query(query_texts=[q], n_results=3)
    print("QUERY:", q, "| DISTANCES:", r["distances"][0], "| METAS:", r["metadatas"][0])
