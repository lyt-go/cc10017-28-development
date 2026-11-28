<template>
  <div class="app-shell">
    <aside class="app-side">
      <h1 class="app-title">岩土工程勘察数据管理系统</h1>
      <nav class="nav-list">
        <RouterLink v-for="item in navItems" :key="item.path" :to="item.path" class="nav-item">
          {{ item.label }}
        </RouterLink>
      </nav>
    </aside>
    <main class="app-main">
      <header class="app-head">
        <span class="head-desc">岩土工程师、钻探技师和试验员共同管理勘察钻孔数据，记录岩土样品试验结果，核验地层分层后按勘察规范编制报告。</span>
        <span class="head-user">当前值班：应用开发组</span>
      </header>
      <RouterView />
    </main>
  </div>
</template>

<script setup lang="ts">
const navItems = [{ label: "运营概览", path: "/" }, { label: "跨模块数据流", path: "/cross-module" }, { label: "项目登记", path: "/project_register" }, { label: "钻孔记录", path: "/borehole_record" }, { label: "地层划分", path: "/stratum_layer" }, { label: "土样采集", path: "/soil_sample" }, { label: "室内试验", path: "/lab_test" }, { label: "原位测试", path: "/in_situ_test" }, { label: "岩样鉴定", path: "/rock_sample" }, { label: "水文观测", path: "/groundwater_obs" }, { label: "钻探日志", path: "/drilling_log" }, { label: "测绘布点", path: "/survey_point" }, { label: "剖面图编绘", path: "/profile_section" }, { label: "测绘交付包", path: "/survey_delivery" }, { label: "承载力分析", path: "/bearing_capacity" }, { label: "物探测试", path: "/seismic_survey" }, { label: "参数统计", path: "/parameter_stat" }, { label: "勘察报告", path: "/survey_report" }, { label: "质量审查", path: "/quality_check" }, { label: "仪器标定", path: "/equipment_calib" }, { label: "数据归档", path: "/data_archive" }]
</script>
