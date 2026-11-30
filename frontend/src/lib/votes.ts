import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

// ---- types (backend services/votes.py) ---------------------------------------

export type VotePaper = { title: string; doi?: string | null; journal?: string | null; link?: string | null; day?: string | null };

export type Vote = {
  key: string;
  vote: 1 | -1;
  /** "zotero": a paper from the feeds added to Zotero later, counted as Relevant */
  source: "button" | "zotero";
  at: string | null;
  title: string;
  doi: string | null;
  journal: string;
  link: string;
  day: string | null;
};

export type VotesResponse = { votes: Vote[]; up: number; down: number; from_zotero: number };

/** The paper's key, as the server makes it: the bare lowercase DOI, else "t:" and the title folded to letters and digits. */
export function voteKey(doi: string | null | undefined, title: string): string {
  const d = (doi ?? "")
    .trim()
    .toLowerCase()
    .replace(/^(https?:\/\/(dx\.)?doi\.org\/|doi:)/, "")
    .replace(/[/.]+$/, "");
  return d.startsWith("10.") ? d : `t:${title.toLowerCase().replace(/[^a-z0-9]+/g, "")}`;
}

export function useVotes() {
  return useQuery({ queryKey: ["votes"], queryFn: () => api<VotesResponse>("/votes"), staleTime: 60_000 });
}

/** The vote on each paper by key, for the rows. */
export function useVoteMap(): Map<string, Vote> {
  const votes = useVotes();
  const data = votes.data;
  const map = new Map<string, Vote>();
  for (const v of data?.votes ?? []) map.set(v.key, v);
  return map;
}

/** Set (1, -1) or take back (0) the vote on a paper; the list updates at once and is replaced by the server's. */
export function useSetVote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: VotePaper & { vote: 1 | -1 | 0 }) => api<VotesResponse>("/votes", { method: "PUT", body: JSON.stringify({ ...body, journal: body.journal ?? "", link: body.link ?? "" }) }),
    onMutate: async (body) => {
      await qc.cancelQueries({ queryKey: ["votes"] });
      const before = qc.getQueryData<VotesResponse>(["votes"]);
      if (before) {
        const key = voteKey(body.doi, body.title);
        const rest = before.votes.filter((v) => v.key !== key);
        const votes: Vote[] =
          body.vote === 0
            ? rest
            : [{ key, vote: body.vote, source: "button", at: new Date().toISOString(), title: body.title, doi: body.doi ?? null, journal: body.journal ?? "", link: body.link ?? "", day: body.day ?? null }, ...rest];
        qc.setQueryData<VotesResponse>(["votes"], { ...before, votes });
      }
      return { before };
    },
    onError: (_e, _b, ctx) => {
      if (ctx?.before) qc.setQueryData(["votes"], ctx.before);
    },
    onSuccess: (data) => qc.setQueryData(["votes"], data),
  });
}
