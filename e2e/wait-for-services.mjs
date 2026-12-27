const required = ["API_BASE_URL", "APP_BASE_URL", "AI_MOCK_BASE_URL"];
for (const name of required) {
  if (!process.env[name]) {
    throw new Error(`${name} is required`);
  }
}

const targets = [
  ["backend", `${process.env.API_BASE_URL}/`],
  ["frontend", `${process.env.APP_BASE_URL}/`],
  ["AI mock", `${process.env.AI_MOCK_BASE_URL}/healthz`],
];

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const maxAttempts = 30;

for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
  try {
    const responses = await Promise.all(
      targets.map(async ([name, url]) => {
        const response = await fetch(url, { signal: AbortSignal.timeout(3000) });
        if (!response.ok) {
          throw new Error(`${name} returned HTTP ${response.status}`);
        }
        return response;
      }),
    );
    await Promise.all(responses.map((response) => response.arrayBuffer()));
    console.log(`PASS backend, frontend, and AI mock are ready (attempt ${attempt})`);
    process.exit(0);
  } catch (error) {
    if (attempt === maxAttempts) {
      throw error;
    }
    if (attempt === 1 || attempt % 5 === 0) {
      console.log(`Waiting for services (attempt ${attempt}/${maxAttempts})`);
    }
    await sleep(2000);
  }
}
