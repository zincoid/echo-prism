<script setup lang="ts">
import {
  FileSearch,
  MessageCircle,
  Table2,
  ThumbsUp,
} from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";
import { sanitizePlainText } from "../utils/markdown";

const store = useWorkbenchStore();

const FILTERS: { key: "ALL" | "S" | "M" | "C" | "R"; label: string }[] = [
  { key: "ALL", label: "全部" },
  { key: "S", label: "S* 基线" },
  { key: "M", label: "M* SQL" },
  { key: "C", label: "C* 原话" },
  { key: "R", label: "R* 楼层" },
];
</script>

<template>
  <aside
    class="w-96 shrink-0 border-l border-slate-800 bg-slate-900/60 flex flex-col h-full overflow-hidden"
  >
    <div class="p-3.5 border-b border-slate-800 space-y-2.5">
      <div class="flex items-center justify-between">
        <span class="text-xs font-semibold text-slate-200 flex items-center gap-1.5">
          <FileSearch class="w-4 h-4 text-sky-400" />
          原始证据溯源抽屉
        </span>
        <span class="text-[11px] font-mono text-slate-400">
          {{ store.evidenceList.length }} 项
        </span>
      </div>

      <div class="grid grid-cols-5 gap-1 bg-slate-950 p-1 rounded-lg border border-slate-800">
        <button
          v-for="f in FILTERS"
          :key="f.key"
          type="button"
          class="py-1 rounded text-[11px] font-medium transition cursor-pointer"
          :class="
            store.evidenceFilter === f.key
              ? 'bg-slate-800 text-white'
              : 'text-slate-400 hover:text-slate-200'
          "
          @click="store.evidenceFilter = f.key"
        >
          {{ f.label }}
        </button>
      </div>
    </div>

    <div class="flex-1 overflow-y-auto p-3 space-y-2.5">
      <div
        v-if="store.evidenceList.length === 0"
        class="text-xs text-slate-500 text-center py-12 px-4"
      >
        发起归因分析后，所有只读 SQL 查询结果与混合检索命中的评论原话均会在此登记编号。点击报告角标即可定位核验。
      </div>

      <div
        v-for="ev in store.evidenceList"
        :id="`evidence-card-${ev.evidence_id}`"
        :key="ev.evidence_id"
        class="rounded-xl border p-3 transition"
        :class="
          store.activeEvidenceId === ev.evidence_id
            ? 'border-sky-400 bg-sky-500/10 ring-1 ring-sky-400/50'
            : 'border-slate-800 bg-slate-950/70 hover:border-slate-700'
        "
        @click="store.activeEvidenceId = ev.evidence_id"
      >
        <div class="flex items-center justify-between gap-2 mb-1.5">
          <div class="flex items-center gap-1.5 min-w-0">
            <span
              class="shrink-0 px-1.5 py-0.5 rounded text-[11px] font-mono font-bold bg-sky-500/20 text-sky-300 border border-sky-500/30"
            >
              {{ ev.evidence_id }}
            </span>
            <span class="text-xs font-semibold text-slate-200 truncate">
              {{ ev.title }}
            </span>
          </div>
          <Table2
            v-if="ev.kind === 'overview' || ev.kind === 'sql'"
            class="w-3.5 h-3.5 text-indigo-400 shrink-0"
          />
          <MessageCircle v-else class="w-3.5 h-3.5 text-emerald-400 shrink-0" />
        </div>

        <p class="text-[11px] text-slate-400 mb-2">{{ ev.summary }}</p>

        <!-- SQL Query & Result Table -->
        <template v-if="ev.kind === 'overview' || ev.kind === 'sql'">
          <pre
            v-if="ev.sql_query"
            class="mb-2 p-2 rounded-lg bg-slate-900 border border-slate-800 text-[10px] font-mono text-slate-300 overflow-x-auto whitespace-pre-wrap"
          >{{ ev.sql_query }}</pre>

          <div
            v-if="ev.rows.length > 0"
            class="overflow-x-auto rounded-lg border border-slate-800"
          >
            <table class="w-full text-left text-[11px]">
              <thead class="bg-slate-900 text-slate-400 font-mono">
                <tr>
                  <th
                    v-for="col in ev.columns"
                    :key="col"
                    class="px-2 py-1 border-b border-slate-800 whitespace-nowrap"
                  >
                    {{ col }}
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-800/70 text-slate-200 font-mono">
                <tr v-for="(row, rIdx) in ev.rows.slice(0, 12)" :key="rIdx">
                  <td
                    v-for="col in ev.columns"
                    :key="col"
                    class="px-2 py-1 whitespace-nowrap"
                  >
                    {{ row[col] ?? "-" }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>

        <!-- Verbatim User Feedback / Thread -->
        <template v-else>
          <blockquote
            class="rounded-lg bg-slate-900/90 border-l-2 border-sky-400 px-2.5 py-2 text-xs text-slate-100 leading-relaxed"
          >
            “{{ sanitizePlainText(ev.quote_text || "") }}”
          </blockquote>

          <div class="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
            <span v-if="ev.author_name">@{{ ev.author_name }}</span>
            <span v-if="ev.item_key" class="font-mono text-slate-500">
              {{ ev.item_key }}
            </span>
            <span
              v-if="ev.like_count !== null && ev.like_count !== undefined"
              class="inline-flex items-center gap-0.5 text-amber-300"
            >
              <ThumbsUp class="w-3 h-3" />
              {{ ev.like_count }}
            </span>
            <span
              v-if="ev.sentiment"
              class="px-1.5 py-0.2 rounded bg-slate-900 border border-slate-800 text-[10px]"
            >
              {{ ev.sentiment }}
            </span>
          </div>

          <!-- Nested Thread Replies -->
          <div
            v-if="ev.thread_replies.length > 0"
            class="mt-2.5 pl-2.5 border-l border-slate-800 space-y-1.5"
          >
            <div
              v-for="(rep, idx) in ev.thread_replies"
              :key="idx"
              class="rounded bg-slate-900/60 p-2 text-[11px] text-slate-300"
            >
              <span class="text-sky-300 font-medium">
                @{{ rep.author_name }}:
              </span>
              {{ sanitizePlainText(String(rep.text || "")) }}
              <span class="text-slate-500 font-mono ml-1">
                (赞 {{ rep.like_count ?? 0 }})
              </span>
            </div>
          </div>
        </template>
      </div>
    </div>
  </aside>
</template>
