import { BarChart, LineChart, PieChart } from 'echarts/charts';
import { AriaComponent, GridComponent, TooltipComponent } from 'echarts/components';
import { init, use, type EChartsCoreOption, type EChartsType } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { useEffect, useRef } from 'react';

use([AriaComponent, GridComponent, TooltipComponent, BarChart, LineChart, PieChart, CanvasRenderer]);

export function Chart({ name, option, className = '', onPoint }: {
  name: string;
  option: EChartsCoreOption;
  className?: string;
  onPoint?: (index: number, series: number) => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const chart = useRef<EChartsType | null>(null);

  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const instance = init(element, null, { renderer: 'canvas' });
    const observer = new ResizeObserver(() => instance.resize());
    chart.current = instance;
    observer.observe(element);
    return () => {
      observer.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    chart.current?.setOption({
      animation: false,
      aria: { enabled: true, label: { description: name } },
      ...option,
    }, { notMerge: true });
  }, [option, name]);

  useEffect(() => {
    const instance = chart.current;
    if (!instance || !onPoint) return;
    const selectPoint = (params: { dataIndex?: number; seriesIndex?: number }) => {
      if (params.dataIndex !== undefined && params.seriesIndex !== undefined) onPoint(params.dataIndex, params.seriesIndex);
    };
    instance.on('click', 'series', selectPoint);
    return () => { instance.off('click', selectPoint); };
  }, [onPoint]);

  return <div ref={container} className={`chart ${className}`} role="img" aria-label={name} />;
}
