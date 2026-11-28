/**
 * The ECharts pieces the audit GUI draws (the Market canvas, the Overview's
 * strip, inventory paths, the flow ring and Sankey), registered once. Static named
 * imports, so the bundler keeps only these; EChart.tsx loads this module on
 * demand, which puts it in its own chunk.
 */
import { BarChart, CustomChart, LineChart, LinesChart, SankeyChart, ScatterChart } from "echarts/charts";
import {
  BrushComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([
  BarChart,
  CustomChart,
  LineChart,
  LinesChart,
  SankeyChart,
  ScatterChart,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
  BrushComponent,
  CanvasRenderer,
]);

export { echarts };
