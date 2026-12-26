<script setup lang="ts">
import { ref } from "vue";
import {
  Database,
  FileSpreadsheet,
  Link2,
  Loader2,
  SlidersHorizontal,
  Trash2,
} from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";

const store = useWorkbenchStore();
const importTab = ref<"link" | "csv">("csv");

const linkUri = ref("");
const linkName = ref("");
const maxComments = ref(400);

const uploadName = ref("");
const selectedFile = ref<File | null>(null);
const fileInputRef = ref<HTMLInputElement | null>(null);
const showMapping = ref(false);
const mapRawText = ref("");
const mapItemKey = ref("");
const mapLikeCount = ref("");

function onFileChange(e: Event): void {
  const input = e.target as HTMLInputElement;
  selectedFile.value = input.files?.[0] ?? null;
}

async function submitLink(): Promise<void> {
  if (!linkUri.value.trim()) return;
  await store.importBilibiliLink(
    linkUri.value.trim(),
    linkName.value.trim(),
    maxComments.value
  );
  linkUri.value = "";
  linkName.value = "";
}

async function submitUpload(): Promise<void> {
  if (!selectedFile.value) return;
  const mapping: Record<string, string> = {};
  if (mapRawText.value.trim()) mapping.raw_text = mapRawText.value.trim();
  if (mapItemKey.value.trim()) mapping.item_key = mapItemKey.value.trim();
  if (mapLikeCount.value.trim()) mapping.like_count = mapLikeCount.value.trim();
  await store.uploadCsvBundle(
    selectedFile.value,
    uploadName.value.trim(),
    mapping
  );
  selectedFile.value = null;
  uploadName.value = "";
  if (fileInputRef.value) {
    fileInputRef.value.value = "";
  }
}

function statusBadgeClass(status: string): string {
  if (status === "ready")
    return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
  if (status === "failed")
    return "bg-rose-500/15 text-rose-300 border-rose-500/30";
  return "bg-amber-500/15 text-amber-300 border-amber-500/30";
}
</script>

<template>
  <aside
    class="w-80 shrink-0 border-r border-slate-800 bg-slate-900/60 flex flex-col h-full overflow-hidden"
  >
    <div class="p-4 border-b border-slate-800">
      <div class="flex items-center justify-between mb-3">
        <span class="text-xs font-semibold uppercase tracking-wider text-slate-400">
          接入数据源
        </span>
        <div class="flex rounded-md bg-slate-950 p-0.5 border border-slate-800">
          <button
            type="button"
            class="px-2.5 py-1 text-xs rounded flex items-center gap-1 transition cursor-pointer"
            :class="
              importTab === 'csv'
                ? 'bg-slate-800 text-white'
                : 'text-slate-400 hover:text-slate-200'
            "
            @click="importTab = 'csv'"
          >
            <FileSpreadsheet class="w-3.5 h-3.5" />
            CSV/ZIP
          </button>
          <button
            type="button"
            class="px-2.5 py-1 text-xs rounded flex items-center gap-1 transition cursor-pointer"
            :class="
              importTab === 'link'
                ? 'bg-slate-800 text-white'
                : 'text-slate-400 hover:text-slate-200'
            "
            @click="importTab = 'link'"
          >
            <Link2 class="w-3.5 h-3.5" />
            B站链接
          </button>
        </div>
      </div>

      <form
        v-if="importTab === 'csv'"
        class="space-y-2.5"
        @submit.prevent="submitUpload"
      >
        <input
          v-model="uploadName"
          type="text"
          placeholder="数据集名称（可选）"
          class="w-full rounded-lg bg-slate-950 border border-slate-800 px-2.5 py-1.5 text-xs text-white focus:border-sky-500 focus:outline-none"
        />
        <input
          ref="fileInputRef"
          type="file"
          accept=".csv,.zip"
          class="block w-full text-xs text-slate-400 file:mr-2 file:rounded-md file:border-0 file:bg-slate-800 file:px-2.5 file:py-1.5 file:text-xs file:text-slate-200 hover:file:bg-slate-700"
          @change="onFileChange"
        />
        <button
          type="button"
          class="flex items-center gap-1 text-[11px] text-slate-400 hover:text-sky-300 cursor-pointer"
          @click="showMapping = !showMapping"
        >
          <SlidersHorizontal class="w-3 h-3" />
          {{ showMapping ? "收起手动列名映射" : "自定义列名映射（默认自动识别）" }}
        </button>
        <div
          v-if="showMapping"
          class="grid grid-cols-1 gap-1.5 p-2 rounded-lg bg-slate-950/80 border border-slate-800"
        >
          <input
            v-model="mapRawText"
            type="text"
            placeholder="评论正文列名 -> raw_text"
            class="rounded bg-slate-900 border border-slate-800 px-2 py-1 text-[11px] text-white"
          />
          <input
            v-model="mapItemKey"
            type="text"
            placeholder="内容ID列名 -> item_key"
            class="rounded bg-slate-900 border border-slate-800 px-2 py-1 text-[11px] text-white"
          />
          <input
            v-model="mapLikeCount"
            type="text"
            placeholder="点赞数列名 -> like_count"
            class="rounded bg-slate-900 border border-slate-800 px-2 py-1 text-[11px] text-white"
          />
        </div>
        <button
          type="submit"
          :disabled="!selectedFile || store.isBusy"
          class="w-full rounded-lg bg-sky-500 hover:bg-sky-400 disabled:opacity-40 text-slate-950 font-semibold py-1.5 text-xs transition cursor-pointer"
        >
          上传并启动批处理管道
        </button>
      </form>

      <form v-else class="space-y-2.5" @submit.prevent="submitLink">
        <input
          v-model="linkUri"
          type="text"
          required
          placeholder="BV号 / bilibili.com 链接 / b23.tv 短链"
          class="w-full rounded-lg bg-slate-950 border border-slate-800 px-2.5 py-1.5 text-xs text-white focus:border-sky-500 focus:outline-none"
        />
        <div class="grid grid-cols-3 gap-2">
          <input
            v-model="linkName"
            type="text"
            placeholder="备注名（可选）"
            class="col-span-2 rounded-lg bg-slate-950 border border-slate-800 px-2.5 py-1.5 text-xs text-white focus:border-sky-500 focus:outline-none"
          />
          <input
            v-model.number="maxComments"
            type="number"
            min="20"
            max="2000"
            title="最大采集评论数"
            class="rounded-lg bg-slate-950 border border-slate-800 px-2 py-1.5 text-xs text-white"
          />
        </div>
        <button
          type="submit"
          :disabled="!linkUri.trim() || store.isBusy"
          class="w-full rounded-lg bg-sky-500 hover:bg-sky-400 disabled:opacity-40 text-slate-950 font-semibold py-1.5 text-xs transition cursor-pointer"
        >
          采集公开指标与楼中楼评论
        </button>
      </form>
    </div>

    <div class="flex-1 overflow-y-auto p-3 space-y-2">
      <div class="flex items-center justify-between px-1 mb-1">
        <span class="text-xs font-semibold text-slate-400 flex items-center gap-1.5">
          <Database class="w-3.5 h-3.5 text-sky-400" />
          数据集列表 ({{ store.datasets.length }})
        </span>
      </div>

      <div
        v-if="store.datasets.length === 0"
        class="text-xs text-slate-500 text-center py-10 px-4"
      >
        暂无数据集，请上传 CSV/ZIP（可使用仓库 examples/ 示例表）或粘贴 B 站链接。
      </div>

      <div
        v-for="ds in store.datasets"
        :key="ds.id"
        class="group rounded-xl border p-3 transition cursor-pointer"
        :class="
          store.selectedDatasetId === ds.id
            ? 'border-sky-500/60 bg-sky-500/10'
            : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
        "
        @click="store.selectDataset(ds.id)"
      >
        <div class="flex items-start justify-between gap-2">
          <h3 class="text-xs font-semibold text-slate-100 line-clamp-2">
            {{ ds.name }}
          </h3>
          <span
            class="shrink-0 inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] border font-medium"
            :class="statusBadgeClass(ds.status)"
          >
            <Loader2
              v-if="ds.status === 'pending' || ds.status === 'processing'"
              class="w-2.5 h-2.5 animate-spin"
            />
            {{ ds.status }}
          </span>
        </div>

        <div class="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-slate-400">
          <span>源: {{ ds.source_type }}</span>
          <span>内容: {{ ds.stats.item_count }}</span>
          <span>有效评论: {{ ds.stats.unique_feedback_count }}</span>
          <span v-if="ds.stats.spam_fold_ratio > 0" class="text-amber-300/90">
            折叠: {{ (ds.stats.spam_fold_ratio * 100).toFixed(1) }}%
          </span>
        </div>

        <div
          v-if="ds.metric_definitions.length > 0"
          class="mt-2 flex flex-wrap gap-1"
        >
          <span
            v-for="m in ds.metric_definitions"
            :key="m.key"
            class="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] font-mono text-slate-400"
          >
            ext:{{ m.key }}
          </span>
        </div>

        <p v-if="ds.error_message" class="mt-1.5 text-[11px] text-rose-400 line-clamp-2">
          {{ ds.error_message }}
        </p>

        <div class="mt-2 flex justify-end opacity-0 group-hover:opacity-100 transition">
          <button
            type="button"
            class="text-[11px] text-slate-500 hover:text-rose-400 flex items-center gap-1 cursor-pointer"
            @click.stop="store.removeDataset(ds.id)"
          >
            <Trash2 class="w-3 h-3" />
            删除
          </button>
        </div>
      </div>
    </div>
  </aside>
</template>
