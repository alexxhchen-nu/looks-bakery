<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="looks-bakery: hornea prompts de imagen a partir de bloques de estilo reutilizables. Una cuadrícula bento de tipo, estilo, paleta y referencia alimenta un solo prompt.">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <b>Español</b>
</p>

# looks-bakery

Una skill para agentes que guarda el *aspecto* de una imagen como bloques reutilizables y lo hornea en un prompt de generación de imágenes cuando lo necesitas. Cambia la paleta, el sujeto o el titular sin reescribir nada, y cada cambio en tu biblioteca pasa por una puerta revisada y reversible.

## El problema

Cuando encuentras un estilo que te gusta, el prompt que lo reproduce es un párrafo largo. Cambiar una sola cosa (un color, el sujeto, el texto) significa reescribirlo a mano, y el estilo se desvía un poco cada vez.

## Cómo funciona

Piensa en una panadería.

| Panadería | looks-bakery | Dónde está |
| --- | --- | --- |
| Ingredientes | **estilos** (textura, luz, nitidez) y **paletas** (conjuntos de colores con nombre) | `assets/pack/src/styles`, `palettes` |
| Recetas | **tipos**: las frases ordenadas que forman un prompt (póster, retrato) | `assets/pack/src/types` |
| Un producto terminado | **referencias**: un aspecto guardado, con sus propios valores e imagen | tu biblioteca |
| Hornear | **render**: rellenar la receta con los ingredientes | `scripts/render.py` |

La fórmula es pequeña:

```text
prompt = los fragmentos del tipo, en orden
         cada {{campo}} se rellena desde: estilo  <  paleta  <  referencia
```

Un tipo es solo un archivo YAML, así que una categoría nueva (foto de producto, pantalla de interfaz, conjunto de iconos) es un archivo nuevo, no código nuevo del motor.

## Ejemplo

```bash
python scripts/render.py example-poster
python scripts/render.py example-poster --palette teal-pink
```

Las primeras frases de cada resultado (hoy el texto del prompt está en chino, porque los fragmentos de `types/*.yml` están en chino; para otro idioma, añade un tipo con fragmentos escritos en ese idioma):

```text
… 上方约 45% 是几乎空白的粉蓝色渐变背景（#7FA6D9），向下过渡为中部的淡奶油黄（#F2E6B0），再过渡到底部的蜜桃色（#F2B38F）…
… 上方约 45% 是几乎空白的青绿色渐变背景（#6CD3BF），向下过渡为中部的淡黄绿色（#D4EBA6），再过渡到底部的粉色（#F4A0AE）…
```

Solo cambió la paleta. Sus colores reemplazan a los anteriores en todos los lugares donde aparecen (fondo, titular, sujeto); el diseño, el sujeto y la redacción siguen igual.

## Instalación

```bash
npx skills add alexxhchen-nu/looks-bakery -g -y
```

Requiere Python 3.10 o superior. El tiempo de ejecución usa solo la biblioteca estándar. Reconstruir el paquete desde sus fuentes YAML necesita PyYAML, solo en el momento de la compilación.

## Uso

| Quieres | Ejecuta |
| --- | --- |
| Listar las referencias | `python scripts/render.py --list` |
| Renderizar una, con otra paleta o estilo si quieres | `python scripts/render.py <id> [--palette NOMBRE] [--style NOMBRE]` |
| Ver qué campos necesita un tipo | `python scripts/describe.py <tipo> --style <estilo>` |
| Guardar, reemplazar o borrar una referencia o paleta | `python scripts/plan.py create / validate / apply` |
| Revisar el paquete, tu biblioteca y los resultados de referencia | `python scripts/validate.py --golden` |

## Escrituras seguras

Solo `scripts/plan.py` escribe en tu biblioteca.

1. **create**: convierte una solicitud en un plan. No se escribe nada.
2. **validate**: simulacro (dry run). Simula la biblioteca terminada, muestra qué cambiará e imprime el resumen del plan.
3. **apply**: solo se ejecuta con el resumen que aprobaste. Si el plan cambió después de la aprobación, se rechaza.

Los planes no válidos no escriben nada. Lo que se sobrescribe o se borra se mueve a `.trash/` en lugar de desaparecer. El progreso se guarda en un archivo de estado aparte, así que una ejecución interrumpida se reanuda sin repetir los pasos ya terminados.

El resumen demuestra que el plan ejecutado es el plan aprobado. No puede demostrar que una persona lo aprobó; la skill indica al agente que te pregunte primero.

## Tu biblioteca

Tus propios datos viven fuera de este repositorio, en `~/looks-bakery/` (usa `LOOKS_BAKERY_HOME` para moverlo): `library/` guarda tus referencias, paletas e imágenes (para mover solo esa carpeta usa `LOOKS_BAKERY_LIBRARY`) y `projects/` es donde van las carpetas de cada tarea (`LOOKS_BAKERY_PROJECTS`). Las imágenes se copian allí; nunca se suben. Un elemento de la biblioteca con el mismo nombre reemplaza al del paquete.

## Lo que no hace

- No genera imágenes.
- No analiza imágenes. Haz tu propio análisis de imagen a prompt y entrega el resultado a la skill para guardarlo.

## Estado

| | |
| --- | --- |
| Pruebas | 60 pasan (render, validación, escrituras con puerta, reanudación) |
| Verificado en | Windows 11, Python 3.12 |
| Otras plataformas | no verificadas |
| Evaluaciones de activación y efectividad | escritas en `evals/`, aún no ejecutadas con un ejecutor aislado |
| Tipos | `poster` (titular sobre un sujeto de medio cuerpo) y `portrait`; el ejemplo de retrato es sintético |

## Estructura del repositorio

```text
SKILL.md              cómo lo usa un agente
scripts/              render, describe, validate, plan, build
assets/pack/src/      fuentes YAML: bloques, tipos, estilos, paletas, ejemplos
assets/pack/dist/     pack.json compilado (lo que lee el tiempo de ejecución)
evals/                casos de activación, casos de efectividad, resultados de referencia
tests/                pruebas de regresión
```

## Ampliación

Nada en el motor conoce pósteres, paletas ni fuentes. Todo lo que varía se registra como datos:

| Para añadir | Qué hacer |
| --- | --- |
| Una categoría nueva (foto de producto, pantalla de interfaz, conjunto de iconos) | añade un archivo en `assets/pack/src/types/` |
| Un tipo nuevo de pieza (por ejemplo, fuentes) | añade unas líneas a `assets/pack/src/kinds.yml` y una carpeta con el mismo nombre |
| Un estilo, una paleta o una referencia | añade un archivo, o agrégalo a tu biblioteca con `plan.py` |

Un tipo de pieza registrado obtiene automáticamente su opción `--<ref_key>` en `render.py` y una acción `add_<ref_key>` en `plan.py`.

## Desarrollo

```bash
python -m unittest discover tests        # todas las pruebas
python scripts/build.py                  # reconstruye pack.json tras editar YAML
python scripts/build.py --check          # falla si pack.json está desactualizado
```

Pon entre comillas las proporciones, porcentajes y tamaños en YAML (`"1:2.00"`); de lo contrario se interpretan como números y el validador los rechaza. Con mise: `mise run test`, `mise run check`.

## Licencia

[MIT](LICENSE)
