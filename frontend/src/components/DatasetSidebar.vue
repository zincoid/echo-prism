<script setup lang="ts">
import {
  FileSpreadsheet,
  FileText,
  Link2,
  Loader2,
  Plus,
  Trash2,
} from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";

const store = useWorkbenchStore();

function sourceLabel(sourceType: string): string {
  if (sourceType === "bilibili") return "B 站公开视频";
  if (sourceType === "csv_package") return "CSV 数据包";
  return sourceType;
}

function statusDotClass(status: string): string {
  if (status === "ready" || status === "completed") return "bg-emerald-500";
  if (status === "completed_with_warnings") return "bg-amber-500";
  if (status === "cancelled") return "bg-slate-400";
  if (status === "failed") return "bg-rose-500";
  return "bg-indigo-500";
}

function statusText(status: string, stage?: string): string {
  if (status === "pending") return "排队中";
  if (status === "processing") {
    if (stage === "fetching") return "采集中";
    if (stage === "cleaning") return "整理中";
    if (stage === "enriching") return "标注中";
    if (stage === "clustering") return "聚类中";
    if (stage === "retrying") return "重试中";
    return "处理中";
  }
  if (status === "cancelled") return "已停止";
  if (status === "failed") return "失败";
  return "就绪";
}

function taskStatusText(status: string): string {
  if (status === "queued") return "排队中";
  if (status === "running") return "分析中";
  if (status === "cancelled") return "已停止";
  if (status === "failed") return "执行失败";
  if (status === "completed_with_warnings") return "已完成 · 含提示";
  if (status === "budget_exhausted") return "已达步数上限";
  return "已完成";
}
</script>

<template>
  <Transition
    enter-active-class="transition-opacity duration-200 ease-out"
    enter-from-class="opacity-0"
    enter-to-class="opacity-100"
    leave-active-class="transition-opacity duration-150 ease-in"
    leave-from-class="opacity-100"
    leave-to-class="opacity-0"
  >
    <div
      v-if="store.isSidebarOpen"
      class="absolute inset-0 z-20 bg-slate-900/20 lg:hidden"
      @click="store.isSidebarOpen = false"
    ></div>
  </Transition>

  <Transition
    enter-active-class="transition duration-200 ease-out"
    enter-from-class="-translate-x-full opacity-0"
    enter-to-class="translate-x-0 opacity-100"
    leave-active-class="transition duration-150 ease-in"
    leave-from-class="translate-x-0 opacity-100"
    leave-to-class="-translate-x-full opacity-0"
  >
    <aside
      v-if="store.isSidebarOpen"
      class="absolute inset-y-0 left-0 z-20 w-64 border-r border-slate-200/80 bg-white flex flex-col shadow-xl lg:shadow-none overflow-hidden"
    >
    <!-- Primary Action -->
    <div class="p-3 border-b border-slate-100">
      <button
        type="button"
        class="h-10 w-full rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white px-3 text-xs font-medium inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
        @click="store.isImportModalOpen = true"
      >
        <Plus class="w-4 h-4 shrink-0" />
        <span>导入数据源</span>
      </button>
    </div>

    <!-- Scrollable Navigation Area (Unified px-3 horizontal grid) -->
    <div class="flex-1 overflow-y-auto px-3 py-3.5 space-y-6">
      <!-- Datasets Section -->
      <section>
        <div class="flex items-center justify-between px-3 mb-2">
          <span class="text-[11px] font-semibold text-slate-400 tracking-wide">
            数据列表
          </span>
          <span class="text-[11px] text-slate-400 tabular-nums">
            {{ store.datasets.length }}
          </span>
        </div>

        <div
          v-if="store.datasets.length === 0"
          class="rounded-xl border border-dashed border-slate-200 px-3 py-6 text-center text-xs text-slate-400 leading-relaxed"
        >
          暂无数据，点击上方按钮上传 CSV/ZIP 或粘贴 B 站链接。
        </div>

        <div v-else class="space-y-1">
          <div
            v-for="ds in store.datasets"
            :key="ds.id"
            class="group relative rounded-xl px-3 py-2.5 flex items-start gap-2.5 transition cursor-pointer"
            :class="
              store.selectedDatasetId === ds.id
                ? 'bg-indigo-50/90 text-indigo-950'
                : 'text-slate-700 hover:bg-slate-100/70'
            "
            @click="store.selectDataset(ds.id)"
          >
            <div
              class="w-4 h-4 mt-0.5 shrink-0 flex items-center justify-center"
              :class="
                store.selectedDatasetId === ds.id
                  ? 'text-indigo-600'
                  : 'text-slate-400'
              "
            >
              <Link2 v-if="ds.source_type === 'bilibili'" class="w-4 h-4" />
              <FileSpreadsheet v-else class="w-4 h-4" />
            </div>

            <div class="min-w-0 flex-1">
              <h3
                class="pr-6 text-[13px] font-medium leading-snug line-clamp-2"
                :class="
                  store.selectedDatasetId === ds.id
                    ? 'text-indigo-950'
                    : 'text-slate-800'
                "
              >
                {{ ds.name }}
              </h3>

              <div
                class="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-slate-500 tabular-nums"
              >
                <span class="truncate">
                  <template v-if="ds.status === 'ready'">
                    {{ ds.stats.item_count }} 篇 ·
                    {{ ds.stats.unique_feedback_count }} 评论
                  </template>
                  <template v-else>
                    {{ sourceLabel(ds.source_type) }}
                  </template>
                </span>

                <span
                  v-if="ds.status === 'pending' || ds.status === 'processing'"
                  class="inline-flex items-center gap-1 text-indigo-600 shrink-0"
                >
                  <Loader2 class="w-3 h-3 animate-spin" />
                  <span>{{ statusText(ds.status, ds.processing_stage) }}</span>
                </span>
                <span
                  v-else-if="ds.status === 'cancelled'"
                  class="inline-flex items-center gap-1.5 text-slate-400 shrink-0"
                >
                  <span class="w-1.5 h-1.5 rounded-full bg-slate-400"></span>
                  <span>已停止</span>
                </span>
                <span
                  v-else-if="ds.status === 'failed'"
                  class="inline-flex items-center gap-1.5 text-rose-600 shrink-0"
                >
                  <span class="w-1.5 h-1.5 rounded-full bg-rose-500"></span>
                  <span>失败</span>
                </span>
                <span
                  v-else
                  class="inline-flex items-center gap-1.5 text-[11px] text-slate-400 shrink-0"
                  :title="sourceLabel(ds.source_type)"
                >
                  <span
                    class="w-1.5 h-1.5 rounded-full shrink-0"
                    :class="statusDotClass(ds.status)"
                  ></span>
                  <span>就绪</span>
                </span>
              </div>

              <p
                v-if="ds.error_message"
                class="mt-1 text-[11px] text-rose-600 line-clamp-2"
              >
                {{ ds.error_message }}
              </p>
            </div>

            <button
              type="button"
              aria-label="删除数据集"
              class="absolute right-2 top-2 w-6 h-6 rounded-md inline-flex items-center justify-center text-slate-400 hover:text-rose-600 hover:bg-white/90 opacity-0 group-hover:opacity-100 transition cursor-pointer"
              title="删除数据集"
              @click.stop="store.removeDataset(ds.id)"
            >
              <Trash2 class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </section>

      <!-- Analysis History Section (Strictly Scoped to Selected Dataset) -->
      <section v-if="store.selectedDataset">
        <div class="flex items-center justify-between px-3 mb-2">
          <span class="text-[11px] font-semibold text-slate-400 tracking-wide">
            分析记录
          </span>
          <button
            v-if="store.currentTask"
            type="button"
            class="text-[11px] font-medium text-indigo-600 hover:text-indigo-700 cursor-pointer"
            @click="store.selectTask(null)"
          >
            + 新提问
          </button>
          <span
            v-else
            class="text-[11px] text-slate-400 tabular-nums"
          >
            {{ store.selectedDatasetTasks.length }}
          </span>
        </div>

        <div
          v-if="store.selectedDatasetTasks.length === 0"
          class="px-3 py-4 text-xs text-slate-400"
        >
          当前数据集暂无分析记录。
        </div>

        <div v-else class="space-y-1">
          <div
            v-for="task in store.selectedDatasetTasks"
            :key="task.id"
            class="group relative rounded-xl px-3 py-2.5 flex items-start gap-2.5 transition cursor-pointer"
            :class="
              store.currentTask?.id === task.id
                ? 'bg-slate-100 text-slate-900 font-medium'
                : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
            "
            @click="store.selectTask(task)"
          >
            <div
              class="w-4 h-4 mt-0.5 shrink-0 flex items-center justify-center text-slate-400"
            >
              <FileText class="w-4 h-4" />
            </div>

            <div class="min-w-0 flex-1">
              <div class="pr-6 text-[13px] leading-snug line-clamp-2">
                {{ task.user_goal }}
              </div>
              <div class="mt-1.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                <Loader2
                  v-if="task.status === 'queued' || task.status === 'running'"
                  class="w-3 h-3 animate-spin text-indigo-500 shrink-0"
                />
                <span
                  v-else-if="task.status !== 'completed'"
                  class="w-1.5 h-1.5 rounded-full shrink-0"
                  :class="statusDotClass(task.status)"
                ></span>
                <span
                  class="truncate"
                  :class="
                    task.status === 'queued' || task.status === 'running'
                      ? 'text-indigo-600'
                      : ''
                  "
                  :title="task.report?.headline || taskStatusText(task.status)"
                >
                  {{ task.report?.headline || taskStatusText(task.status) }}
                </span>
              </div>
            </div>

            <button
              type="button"
              aria-label="删除分析记录"
              class="absolute right-2 top-2 w-6 h-6 rounded-md inline-flex items-center justify-center text-slate-400 hover:text-rose-600 hover:bg-white/90 opacity-0 group-hover:opacity-100 transition cursor-pointer"
              title="删除分析记录"
              @click.stop="store.removeTask(task.id)"
            >
              <Trash2 class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </section>
    </div>
    </aside>
  </Transition>
</template>
