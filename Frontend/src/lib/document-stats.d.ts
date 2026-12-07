export function countDocuments(documents: { status: string }[]): {
  materials: number;
  processed: number;
  processing: number;
  failed: number;
};
