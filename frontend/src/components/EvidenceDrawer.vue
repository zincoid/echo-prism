<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import {
  ChevronDown,
  ChevronRight,
  Code2,
  FileSearch,
  MessageCircle,
  Table2,
  ThumbsUp,
  X,
} from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";
import { sanitizePlainText } from "../utils/markdown";

const store = useWorkbenchStore();
const expandedSqlIds = ref<Record<string, boolean>>({});

const FILTERS: { key: "ALL" | "S" | "M" | "C" | "R"; label: string }[] = [
  { key: "ALL", label: "全部" },
  { key: "S", label: "基线 S" },
  { key: "M", label: "统计 M" },
  { key: "C", label: "原话 C" },
  { key: "R", label: "楼层 R" },
];

const SENTIMENT_META: Record<string, { label: string; cls: string }> = {
  negative: { label: "负面", cls: "bg-rose-50 text-rose-700 border-rose-200/80" },
  positive: {
    label: "正面",
    cls: "bg-emerald-50 text-emerald-700 border-emerald-200/80",
  },
  neutral: {
    label: "中性",
    cls: "bg-slate-100 text-slate-600 border-slate-200/80",
  },
};

function sentimentInfo(val: string): { label: string; cls: string } {
  return (
    SENTIMENT_META[val] ?? {
      label: val,
      cls: "bg-slate-100 text-slate-600 border-slate-200/80",
    }
  );
}

function toggleCard(evidenceId: string): void {
  store.activeEvidenceId =
    store.activeEvidenceId === evidenceId ? null : evidenceId;
}

function toggleSql(evidenceId: string): void {
  expandedSqlIds.value[evidenceId] = !expandedSqlIds.value[evidenceId];
}

function handleKeydown(e: KeyboardEvent): void {
  if (e.key === "Escape" && store.isEvidenceDrawerOpen) {
    store.closeEvidenceDrawer();
  }
}

onMounted(() => window.addEventListener("keydown", handleKeydown));
onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown));
</script>

<template>
  <Transition
    enter-active-class="transition duration-200 ease-out"
    enter-from-class="translate-x-full opacity-0"
    enter-to-class="translate-x-0 opacity-100"
    leave-active-class="transition duration-150 ease-in"
    leave-from-class="translate-x-0 opacity-100"
    leave-to-class="translate-x-full opacity-0"
  >
    <aside
      v-if="store.isEvidenceDrawerOpen"
      class="fixed right-0 top-14 bottom-0 z-30 w-full max-w-[460px] bg-white border-l border-slate-200/90 shadow-[-8px_0_30px_rgba(15,23,42,0.08)] flex flex-col"
    >
      <!-- Drawer Header -->
      <div class="px-5 py-4 border-b border-slate-100 space-y-3 shrink-0">
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <FileSearch class="w-4 h-4 text-indigo-600" />
            <h2 class="text-sm font-semibold text-slate-900">证据溯源</h2>
            <span
              class="px-1.5 py-0.5 rounded-md bg-slate-100 text-[11px] font-medium text-slate-600 tabular-nums"
            >
              {{ store.evidenceList.length }} 项
            </span>
          </div>

          <button
            type="button"
            aria-label="关闭抽屉"
            class="h-8 w-8 rounded-lg inline-flex items-center justify-center text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition cursor-pointer"
            title="关闭抽屉 (Esc)"
            @click="store.closeEvidenceDrawer()"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <!-- Clean Filter Pills -->
        <div class="grid grid-cols-5 gap-1 p-1 rounded-xl bg-slate-100/90">
          <button
            v-for="f in FILTERS"
            :key="f.key"
            type="button"
            class="py-1.5 rounded-lg text-[11px] font-medium transition cursor-pointer"
            :class="
              store.evidenceFilter === f.key
                ? 'bg-white text-slate-900 shadow-xs'
                : 'text-slate-500 hover:text-slate-800'
            "
            @click="store.evidenceFilter = f.key"
          >
            {{ f.label }}
          </button>
        </div>
      </div>

      <!-- Focused Accordion Evidence List -->
      <div class="flex-1 overflow-y-auto p-4 space-y-2.5 bg-[#F8FAFC]/60">
        <div
          v-if="store.evidenceList.length === 0"
          class="rounded-xl border border-dashed border-slate-200 bg-white py-12 px-5 text-center text-xs text-slate-400 leading-relaxed"
        >
          当前筛选下暂无证据条目。
        </div>

        <div
          v-for="ev in store.evidenceList"
          :id="`evidence-card-${ev.evidence_id}`"
          :key="ev.evidence_id"
          class="rounded-xl border bg-white transition overflow-hidden"
          :class="
            store.activeEvidenceId === ev.evidence_id
              ? 'border-indigo-300 ring-2 ring-indigo-500/10 shadow-xs'
              : 'border-slate-200/80 hover:border-slate-300'
          "
        >
          <!-- Compact Summary Header (Always Visible) -->
          <button
            type="button"
            class="w-full text-left px-3.5 py-3 space-y-1 cursor-pointer"
            @click="toggleCard(ev.evidence_id)"
          >
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2 min-w-0 flex-1">
                <span
                  class="h-5 min-w-7 px-1.5 shrink-0 rounded-md text-[11px] font-mono font-semibold border inline-flex items-center justify-center"
                  :class="
                    store.activeEvidenceId === ev.evidence_id
                      ? 'bg-indigo-600 text-white border-indigo-600'
                      : 'bg-indigo-50 text-indigo-700 border-indigo-200/80'
                  "
                >
                  {{ ev.evidence_id }}
                </span>

                <span class="text-[13px] font-semibold text-slate-900 truncate">
                  {{ ev.title }}
                </span>
              </div>

              <div class="flex items-center gap-1.5 shrink-0 text-slate-400">
                <Table2
                  v-if="ev.kind === 'overview' || ev.kind === 'sql'"
                  class="w-3.5 h-3.5 text-indigo-400"
                />
                <MessageCircle v-else class="w-3.5 h-3.5 text-emerald-500" />
                <ChevronDown
                  v-if="store.activeEvidenceId === ev.evidence_id"
                  class="w-3.5 h-3.5 text-slate-500"
                />
                <ChevronRight v-else class="w-3.5 h-3.5" />
              </div>
            </div>

            <p class="pl-9 text-xs text-slate-500 line-clamp-1">
              {{ ev.summary }}
            </p>
          </button>

          <!-- Expanded Detail Body (Only for Active Evidence) -->
          <div
            v-if="store.activeEvidenceId === ev.evidence_id"
            class="px-3.5 pb-3.5 pt-2 border-t border-slate-100 space-y-3"
          >
            <!-- Tabular SQL / Overview Data -->
            <template v-if="ev.kind === 'overview' || ev.kind === 'sql'">
              <div
                v-if="ev.rows.length > 0"
                class="overflow-x-auto rounded-lg border border-slate-200/80"
              >
                <table class="w-full text-left text-xs tabular-nums">
                  <thead class="bg-slate-50 text-slate-500 font-medium">
                    <tr>
                      <th
                        v-for="col in ev.columns"
                        :key="col"
                        class="px-2.5 py-2 border-b border-slate-200/80 whitespace-nowrap font-mono text-[11px]"
                      >
                        {{ col }}
                      </th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-slate-100 text-slate-700">
                    <tr
                      v-for="(row, rIdx) in ev.rows.slice(0, 12)"
                      :key="rIdx"
                      class="hover:bg-slate-50/70"
                    >
                      <td
                        v-for="col in ev.columns"
                        :key="col"
                        class="px-2.5 py-1.5 whitespace-nowrap"
                      >
                        {{ row[col] ?? "-" }}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <!-- Collapsible SQL Query -->
              <div v-if="ev.sql_query">
                <button
                  type="button"
                  class="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-500 hover:text-indigo-600 transition cursor-pointer"
                  @click.stop="toggleSql(ev.evidence_id)"
                >
                  <Code2 class="w-3.5 h-3.5" />
                  <span>
                    {{ expandedSqlIds[ev.evidence_id] ? "隐藏 SQL 语句" : "查看只读 SQL 语句" }}
                  </span>
                </button>
                <pre
                  v-if="expandedSqlIds[ev.evidence_id]"
                  class="mt-2 p-3 rounded-lg bg-slate-50 border border-slate-200/80 text-[11px] font-mono text-slate-700 overflow-x-auto whitespace-pre-wrap leading-relaxed"
                >{{ ev.sql_query }}</pre>
              </div>
            </template>

            <!-- Verbatim User Feedback / Thread -->
            <template v-else>
              <blockquote
                class="rounded-xl bg-slate-50 border-l-3 border-indigo-500 px-3.5 py-3 text-sm text-slate-800 leading-relaxed"
              >
                “{{ sanitizePlainText(ev.quote_text || "") }}”
              </blockquote>

              <div class="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <span v-if="ev.author_name" class="font-medium text-slate-700">
                  @{{ ev.author_name }}
                </span>
                <span
                  v-if="ev.item_key"
                  class="font-mono text-[11px] text-slate-400"
                >
                  {{ ev.item_key }}
                </span>
                <span
                  v-if="ev.like_count !== null && ev.like_count !== undefined"
                  class="inline-flex items-center gap-1 text-amber-600 tabular-nums"
                >
                  <ThumbsUp class="w-3 h-3" />
                  {{ ev.like_count }}
                </span>
                <span
                  v-if="ev.sentiment"
                  class="px-2 py-0.5 rounded-full border text-[11px] font-medium"
                  :class="sentimentInfo(ev.sentiment).cls"
                >
                  {{ sentimentInfo(ev.sentiment).label }}
                </span>
              </div>

              <!-- Nested Thread Replies -->
              <div
                v-if="ev.thread_replies.length > 0"
                class="pt-1 pl-3 border-l-2 border-slate-200 space-y-2"
              >
                <div class="text-[11px] font-medium text-slate-400">
                  楼中楼回复（{{ ev.thread_replies.length }}）
                </div>
                <div
                  v-for="(rep, idx) in ev.thread_replies"
                  :key="idx"
                  class="rounded-lg bg-slate-50/90 border border-slate-100 px-3 py-2 text-xs text-slate-700 leading-relaxed"
                >
                  <span class="font-semibold text-indigo-700">
                    @{{ rep.author_name }}：
                  </span>
                  <span>{{ sanitizePlainText(String(rep.text || "")) }}</span>
                  <span class="text-slate-400 tabular-nums ml-1.5">
                    赞 {{ rep.like_count ?? 0 }}
                  </span>
                </div>
              </div>
            </template>
          </div>
        </div>
      </div>
    </aside>
  </Transition>
</template>
