import L from 'leaflet'
import type { WorldTerrainHandle } from '../worldTerrainScene'

export interface LeafletPerspectiveProjection {
  /** 相机变化后刷新既有 Marker/Path/DivOverlay，不重建业务图层。 */
  refresh(): void
  /** 恢复 Leaflet 原始平面投影与缩放动画，并按平面投影重排地图上的全部图层。 */
  restore(): void
}

type MapWithZoomState = L.Map & { _zoomAnimated?: boolean }
type DivOverlayWithPosition = L.Layer & { _updatePosition?: () => void }

const FAR_OFFSCREEN = -100_000

type MarkerWithUpdate = L.Marker & { update: () => void }

function updateMarker(marker: L.Marker) {
  (marker as MarkerWithUpdate).update()
}

function setPathSvgTransform(path: L.Path, value: string) {
  const element = path.getElement() as SVGElement | null | undefined
  const svg = element?.ownerSVGElement
  if (svg) svg.style.transform = value
}

/**
 * 把 Leaflet 的公开正/逆坐标转换委托给 Three 透视相机。
 * 业务层仍然创建原来的 Marker/Popup/Polyline；这里不平行实现第二套故事对象投影。
 */
export function installLeafletPerspectiveProjection(
  map: L.Map,
  terrain: WorldTerrainHandle,
  groups: () => (L.LayerGroup | null)[],
): LeafletPerspectiveProjection {
  const originalLatLngToLayerPoint = map.latLngToLayerPoint.bind(map)
  const originalLayerPointToLatLng = map.layerPointToLatLng.bind(map)
  const originalContainerPointToLayerPoint = map.containerPointToLayerPoint.bind(map)
  const originalLayerPointToContainerPoint = map.layerPointToContainerPoint.bind(map)
  const zoomState = map as MapWithZoomState
  const previousZoomAnimated = zoomState._zoomAnimated
  const previousZoomAnimationOption = map.options.zoomAnimation
  let restored = false

  // 先收尾可能仍在飞行的平面取景，再把 mapPane 归位；否则旧 pan 偏移会与透视投影叠加。
  map.stop()
  map.setView(map.getCenter(), map.getZoom(), { animate: false })
  // CSS zoom 是平面仿射变换，与透视相机竞争时必然把故事层拉漂；Three 自己负责过渡。
  zoomState._zoomAnimated = false
  map.options.zoomAnimation = false

  map.latLngToLayerPoint = (latlng) => {
    const ll = L.latLng(latlng)
    const projected = terrain.projectPoint([ll.lng, ll.lat])
    const screen = projected.visible
      ? L.point(projected.x, projected.y)
      : L.point(FAR_OFFSCREEN, FAR_OFFSCREEN)
    // containerPointToLayerPoint([0,0]) = -mapPanePos；减掉它即得到 Leaflet layerPoint。
    return screen.subtract(originalContainerPointToLayerPoint(L.point(0, 0)))
  }

  map.layerPointToLatLng = (point) => {
    const containerPoint = originalLayerPointToContainerPoint(L.point(point))
    const world = terrain.unprojectPoint([containerPoint.x, containerPoint.y])
    return world ? L.latLng(world[1], world[0]) : originalLayerPointToLatLng(point)
  }

  /**
   * @param backToFlat true = 正在恢复平面投影：遍历地图上的全部图层，并按平面投影重排图片/线稿覆盖层。
   */
  function refreshLayers(backToFlat: boolean) {
    const visit = (layer: L.Layer) => {
      if (layer instanceof L.Marker) {
        updateMarker(layer)
      } else if (layer instanceof L.Path) {
        setPathSvgTransform(layer, backToFlat ? '' : 'translate3d(0px, 0px, 0px)')
        layer.redraw()
      } else if (layer instanceof L.ImageOverlay) {
        // Image/SVGOverlay 的像素尺寸与位置是在 addTo / setBounds 时按「当时的投影」一次算好的。
        // 切回 2D 时 Vue 监听器会先于 3D 卸载重建线稿——那一刻透视投影还在，线稿被算成十万像素、甩到视口外；
        // 投影恢复后必须重算。透视档自己不碰它们（3D 只覆盖空白图集，此时不该有这类图层）。
        if (backToFlat) layer.setBounds(layer.getBounds())
      } else if (layer instanceof L.LayerGroup) {
        layer.eachLayer(visit)
      }
    }
    if (backToFlat) {
      map.eachLayer(visit)
    } else {
      for (const group of groups()) {
        if (group) visit(group)
      }
    }
    map.eachLayer((layer) => {
      if (layer instanceof L.Popup || layer instanceof L.Tooltip) {
        (layer as DivOverlayWithPosition)._updatePosition?.()
      }
    })
  }

  return {
    refresh() {
      if (!restored) refreshLayers(false)
    },
    restore() {
      if (restored) return
      restored = true
      map.latLngToLayerPoint = originalLatLngToLayerPoint
      map.layerPointToLatLng = originalLayerPointToLatLng
      zoomState._zoomAnimated = previousZoomAnimated
      map.options.zoomAnimation = previousZoomAnimationOption
      map.stop()
      map.setView(map.getCenter(), map.getZoom(), { animate: false })
      // 先恢复函数再重排：2D 切回时不留下任何透视像素坐标、SVG transform 或按透视算出的覆盖层尺寸。
      refreshLayers(true)
    },
  }
}
