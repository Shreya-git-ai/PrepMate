import assert from "node:assert/strict";
import test from "node:test";

import { countDocuments } from "./document-stats.js";

test("dashboard counts include each processing state and failed materials", () => {
  assert.deepEqual(
    countDocuments([
      { status: "processed" },
      { status: "pending" },
      { status: "processing" },
      { status: "failed" },
    ]),
    { materials: 4, processed: 1, processing: 2, failed: 1 },
  );
});
