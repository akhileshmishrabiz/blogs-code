import { useState, type FormEvent } from "react";

type ObjectSummary = {
  key: string;
  size: number;
  size_human: string;
  last_modified: string | null;
};

type Listing = {
  bucket: string;
  prefix: string;
  count: number;
  total_human: string;
  truncated: boolean;
  objects: ObjectSummary[];
};

export default function App() {
  const [bucket, setBucket] = useState("");
  const [prefix, setPrefix] = useState("");
  const [listing, setListing] = useState<Listing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function load(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const url = `/api/buckets/${encodeURIComponent(bucket)}/objects?prefix=${encodeURIComponent(prefix)}`;
      const res = await fetch(url);
      const body = await res.json();
      if (!res.ok) throw new Error(body.error ?? `HTTP ${res.status}`);
      setListing(body as Listing);
    } catch (err) {
      setListing(null);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 900, margin: "2rem auto", padding: "0 1rem" }}>
      <h1>s3-browser</h1>
      <form onSubmit={load} style={{ display: "flex", gap: "0.5rem", marginBottom: "1rem" }}>
        <input required placeholder="bucket" value={bucket} onChange={(e) => setBucket(e.target.value)} />
        <input placeholder="prefix (optional)" value={prefix} onChange={(e) => setPrefix(e.target.value)} />
        <button type="submit" disabled={loading}>
          {loading ? "Loading..." : "List objects"}
        </button>
      </form>

      {error && <p style={{ color: "crimson" }}>{error}</p>}

      {listing && (
        <>
          <p>
            {listing.count} objects, {listing.total_human} total
            {listing.truncated && " (showing the first 200, narrow the prefix to see more)"}
          </p>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                <th align="left">Key</th>
                <th align="right">Size</th>
                <th align="left">Last modified</th>
              </tr>
            </thead>
            <tbody>
              {listing.objects.map((o) => (
                <tr key={o.key}>
                  <td>{o.key}</td>
                  <td align="right">{o.size_human}</td>
                  <td>{o.last_modified ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </main>
  );
}
