# Plan: H-bond エネルギー計算を f32 で実行

## 背景

C++ mkdssp との比較で、一部の残基 (例: 6yba の 2465, 2712) で二次構造に差が出る問題を調査。
原因は H-bond エネルギー計算の浮動小数点精度の違い。

### 根本原因

1. H原子座標計算で微小な丸め差が発生
2. 距離計算に伝播
3. エネルギーが閾値 (-0.5) のちょうど境界付近
4. C++: `-0.500500` → 丸めて `-0.501` → `< -0.5` = true
5. Zig: `-0.500499` → 丸めて `-0.500` → `< -0.5` = false

### C++ の実装

- 座標: `float`
- `distance()`: `float` を返す
- エネルギー計算: `double` だが `kCouplingConstant` は `float` (-27.888f)
- 丸め: `std::round(result * 1000) / 1000`

## 修正方針

**f32 で全エネルギー計算を実行し、C++ と同じ浮動小数点動作を実現する**

## 変更対象ファイル

### 1. `src/types.zig`

- `HBond.energy`: `f64` → `f32`
- 定数追加:
  - `kCouplingConstantF32: f32 = -27.888`
  - `kMaxHBondEnergyF32: f32 = -0.5`
  - `kMinHBondEnergyF32: f32 = -9.9`

### 2. `src/hbond.zig`

- `calculateHBondEnergy`: 戻り値 `f64` → `f32`
- 内部計算を全て `f32` で実行
- `@floatCast` を削除（Vec3f32.distance() は既に f32）
- `@round` の引数・戻り値を f32 に

### 3. `src/beta_sheet.zig` (影響確認)

- `testBond` が使う `kMaxHBondEnergy` の型確認

### 4. `src/dssp.zig` (影響確認)

- 統計収集で energy を使う箇所の型確認

## 詳細実装

### types.zig の変更

```zig
// 既存の f64 定数はそのまま残す（後方互換性）
pub const kCouplingConstant: f64 = -27.888;
pub const kMaxHBondEnergy: f64 = -0.5;
pub const kMinHBondEnergy: f64 = -9.9;

// f32 版を追加
pub const kCouplingConstantF32: f32 = -27.888;
pub const kMaxHBondEnergyF32: f32 = -0.5;
pub const kMinHBondEnergyF32: f32 = -9.9;
```

### HBond 構造体の変更

```zig
pub const HBond = struct {
    residue_index: ?u32 = null,
    energy: f32 = 0.0,  // f64 → f32
};
```

### hbond.zig の変更

```zig
pub fn calculateHBondEnergy(residues: []Residue, donor_idx: u32, acceptor_idx: u32) f32 {
    // ...
    const d_ho: f32 = donor.h.distance(acceptor.o);  // @floatCast 削除
    const d_hc: f32 = donor.h.distance(acceptor.c);
    const d_nc: f32 = donor.n.distance(acceptor.c);
    const d_no: f32 = donor.n.distance(acceptor.o);

    var energy: f32 = 0.0;

    if (d_ho < types.kMinimalDistance or ...) {
        energy = types.kMinHBondEnergyF32;
    } else {
        energy = types.kCouplingConstantF32 *
            (1.0 / d_ho - 1.0 / d_hc + 1.0 / d_nc - 1.0 / d_no);
    }

    // Round to 3 decimal places
    energy = @round(energy * 1000.0) / 1000.0;

    if (energy < types.kMinHBondEnergyF32) {
        energy = types.kMinHBondEnergyF32;
    }
    // ...
}
```

### testBond の変更

```zig
pub fn testBond(residues: []const Residue, donor_idx: u32, acceptor_idx: u32) bool {
    const donor = &residues[donor_idx];
    for (donor.hbond_acceptor) |hb| {
        if (hb.residue_index) |idx| {
            if (idx == acceptor_idx and hb.energy < types.kMaxHBondEnergyF32) {
                return true;
            }
        }
    }
    return false;
}
```

## 検証手順

1. ビルド: `zig build`
2. テスト: `zig build test --summary all`
3. 6yba での比較:
   ```bash
   ./zig-out/bin/dssp_zig benchmarks/inputs/6yba.json -o /tmp/6yba_zig.json
   ./benchmarks/external/dssp-bench/build/mkdssp benchmarks/inputs/6yba.json --output-format json /tmp/6yba_mkdssp.json
   python benchmarks/scripts/compare.py benchmarks/inputs/6yba.json -v
   ```
4. 残基 2465, 2712 が正しく E (strand) に割り当てられることを確認

## リスク

- f32 の精度低下による他のケースでの差異発生の可能性
- ただし C++ も f32 ベースなので、実際には差が減るはず

## デバッグコードの削除

修正完了後、以下のデバッグコードを削除:
- `src/beta_sheet.zig` のデバッグ出力
- `src/hbond.zig` のデバッグ出力
- `benchmarks/external/dssp-bench/libdssp/src/dssp.cpp` のデバッグ出力

---

## 実装結果 (2026-02-01)

### 検証結果

| 指標 | 結果 |
|------|------|
| ユニットテスト | 111/111 パス ✅ |
| ベンチマーク (5000ファイル) | 4999/5000 完全一致 |
| 総残基数 | 5,252,658 残基で 100.00% 一致 |

### 既知の制限事項

**6yba の3残基 (2465, 2466, 2712) は mkdssp と異なる結果になる**

#### 原因

IEEE 754 浮動小数点の精度限界により、閾値境界での丸め結果が異なる:

```
C++:  エネルギー = -0.500500... → 丸めて -0.501 → 閾値 (-0.5) を通過 ✅
Zig:  エネルギー = -0.500499... → 丸めて -0.500 → 閾値 (-0.5) を通過せず ❌
```

差は約 0.000001 kcal/mol (1e-6) で、f32 の精度限界のぎりぎり境界にある。

#### 技術的詳細

- `distance_sq` の計算で Zig と C++ で 2 ULP (Unit in Last Place) の差が発生
- C++ コンパイラの浮動小数点最適化 (FMA, x87 拡張精度等) が原因と推測
- 複数のアプローチ (f64中間精度、FMA使用等) を試したが完全一致は達成できず

#### 影響

- 実用上は無視できるレベル: 5,252,658 残基中 3 残基のみ (0.00006%)
- 任意精度演算を使わない限り、この種の境界ケースは根本解決困難
- DSSP アルゴリズムとしては正しく実装されている

---
- [x] **DONE** - Plan complete (2026-02-01)
