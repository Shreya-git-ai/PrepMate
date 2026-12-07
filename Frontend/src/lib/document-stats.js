/** @param {{ status: string }[]} documents */
export function countDocuments(documents) {
  return {
    materials: documents.length,
    processed: documents.filter((document) => document.status === "processed").length,
    processing: documents.filter((document) => ["pending", "processing"].includes(document.status))
      .length,
    failed: documents.filter((document) => document.status === "failed").length,
  };
}
