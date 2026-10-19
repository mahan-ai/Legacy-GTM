import { convexTest } from "convex-test";
import { describe, expect, test } from "vitest";
import { makeFunctionReference } from "convex/server";
import schema from "./schema";

const modules = import.meta.glob("./**/*.ts");
const amend = makeFunctionReference<"mutation">("control:amendStepCasing");


describe("amendStepCasing (bug hunt 2026-10-19 P1)", () => {
  test("refuses a non-human actor before anything else", async () => {
    const t = convexTest(schema, modules);
    await expect(t.mutation(amend, { orderKey: "x", stepId: "m1", text: "A", by: "agent", reason: "r" })).rejects.toThrow(/named human/);
  });
  test("refuses an unknown order", async () => {
    const t = convexTest(schema, modules);
    await expect(t.mutation(amend, { orderKey: "nope", stepId: "m1", text: "A", by: "luka", reason: "r" })).rejects.toThrow(/no enrollment/);
  });
});
