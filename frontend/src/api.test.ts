import {
  context,
  createTraceState,
  ROOT_CONTEXT,
  trace,
  type Context,
  type ContextManager,
  type SpanContext,
} from "@opentelemetry/api";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";

const TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736";
const SPAN_ID = "00f067aa0ba902b7";

const fetchMock = vi.fn<typeof fetch>();

class TestContextManager implements ContextManager {
  private current: Context = ROOT_CONTEXT;

  active(): Context {
    return this.current;
  }

  with<A extends unknown[], F extends (...args: A) => ReturnType<F>>(
    newContext: Context,
    fn: F,
    thisArg?: ThisParameterType<F>,
    ...args: A
  ): ReturnType<F> {
    const previous = this.current;
    this.current = newContext;
    try {
      return fn.call(thisArg, ...args);
    } finally {
      this.current = previous;
    }
  }

  bind<T>(_context: Context, fn: T): T {
    return fn;
  }

  enable(): this {
    return this;
  }

  disable(): this {
    this.current = ROOT_CONTEXT;
    return this;
  }
}

beforeAll(() => {
  context.setGlobalContextManager(new TestContextManager());
});

afterAll(() => {
  context.disable();
});

function sentHeaders(call = 0): Headers {
  return new Headers(fetchMock.mock.calls[call][1]?.headers);
}

async function withSpanContext(spanContext: SpanContext): Promise<void> {
  const span = trace.wrapSpanContext(spanContext);
  const active = trace.setSpan(context.active(), span);
  await context.with(active, () => api.listGoals());
}

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(() =>
    Promise.resolve(
      new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }),
    ),
  );
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("W3C trace context propagation", () => {
  it("does not create or propagate a context when browser instrumentation is absent", async () => {
    await api.listGoals();

    expect(sentHeaders().has("traceparent")).toBe(false);
    expect(sentHeaders().has("tracestate")).toBe(false);
    expect(sentHeaders().get("content-type")).toBe("application/json");
  });

  it("injects the active traceparent and tracestate into API requests", async () => {
    const traceState = createTraceState().set("vendor", "opaqueValue");
    await withSpanContext({ traceId: TRACE_ID, spanId: SPAN_ID, traceFlags: 1, traceState });

    expect(sentHeaders().get("traceparent")).toBe(`00-${TRACE_ID}-${SPAN_ID}-01`);
    expect(sentHeaders().get("tracestate")).toBe("vendor=opaqueValue");
  });

  it("propagates an unsampled context without changing its sampling decision", async () => {
    await withSpanContext({ traceId: TRACE_ID, spanId: SPAN_ID, traceFlags: 0 });

    expect(sentHeaders().get("traceparent")).toBe(`00-${TRACE_ID}-${SPAN_ID}-00`);
    expect(sentHeaders().has("tracestate")).toBe(false);
  });

  it("does not inject an invalid all-zero span context", async () => {
    await withSpanContext({
      traceId: "00000000000000000000000000000000",
      spanId: "0000000000000000",
      traceFlags: 1,
    });

    expect(sentHeaders().has("traceparent")).toBe(false);
    expect(sentHeaders().has("tracestate")).toBe(false);
  });

  it("uses the current context for each request and does not leak it afterwards", async () => {
    await withSpanContext({ traceId: TRACE_ID, spanId: SPAN_ID, traceFlags: 1 });
    await withSpanContext({
      traceId: "0af7651916cd43dd8448eb211c80319c",
      spanId: "b7ad6b7169203331",
      traceFlags: 1,
    });
    await api.listGoals();

    expect(sentHeaders(0).get("traceparent")).toBe(`00-${TRACE_ID}-${SPAN_ID}-01`);
    expect(sentHeaders(1).get("traceparent")).toBe(
      "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01",
    );
    expect(sentHeaders(2).has("traceparent")).toBe(false);
  });
});
