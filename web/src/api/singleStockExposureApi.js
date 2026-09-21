const API_BASE_URL = "";

export async function fetchSingleStockExposure() {
  const token = localStorage.getItem("fus_access_token");

  const response = await fetch(
    `${API_BASE_URL}/api/single-stock-exposure`,
    {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
      },
    },
  );

  const data = await response.json();

  if (!response.ok) {
    throw new Error(
      data?.error?.message ||
        data?.detail ||
        "Failed to load Single Stock Exposure data.",
    );
  }

  return data;
}