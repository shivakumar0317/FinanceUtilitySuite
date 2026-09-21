const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || ""
).replace(/\/+$/, "");

export async function fetchMTFStockMaster(token) {
  const url = `${API_BASE_URL}/api/mtf/stock-master`;

  const response = await fetch(url, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json",
    },
  });

  if (!response.ok) {
    let message =
      `MTF Stock Master request failed (${response.status}).`;

    try {
      const body = await response.json();

      if (body?.error?.message) {
        message = body.error.message;
      } else if (body?.detail) {
        message =
          typeof body.detail === "string"
            ? body.detail
            : JSON.stringify(body.detail);
      }
    } catch {
      // Keep HTTP status message.
    }

    throw new Error(message);
  }

  return response.json();
}