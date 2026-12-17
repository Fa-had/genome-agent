import assert from "node:assert/strict";
import { test } from "node:test";

import { nearDailyLimit } from "./usage.ts";

const provider = { requests: 0, tokens: 0, daily_requests: 50, daily_tokens: 1000 };

test("warns from exactly 80% of the request or token limit", () => {
  assert.equal(nearDailyLimit([{ ...provider, requests: 39, tokens: 799 }]), false);
  assert.equal(nearDailyLimit([{ ...provider, requests: 40 }]), true);
  assert.equal(nearDailyLimit([{ ...provider, tokens: 800 }]), true);
});

test("one provider near its limit is enough", () => {
  assert.equal(nearDailyLimit([provider, { ...provider, requests: 50 }]), true);
});

test("no limit or no providers means no warning", () => {
  assert.equal(nearDailyLimit([{ requests: 999, tokens: 999999, daily_requests: null, daily_tokens: null }]), false);
  assert.equal(nearDailyLimit([]), false);
});
