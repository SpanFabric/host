"""Conservative pre-build screen for osy/dxvk e3386161, never a hardware verdict."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

# src/dxvk/dxvk_device_info.cpp getFeatureList(), checkDeviceCompatibility(),
# dxvk_device_info.h extension mapping, dxvk_limits.h. Fail closed on unknowns.
BITS = """
depthBiasClamp depthClamp dualSrcBlend fillModeNonSolid fragmentStoresAndAtomics
fullDrawIndexUint32 geometryShader imageCubeArray independentBlend multiDrawIndirect
multiViewport occlusionQueryPrecise robustBufferAccess sampleRateShading samplerAnisotropy
shaderClipDistance shaderCullDistance shaderImageGatherExtended shaderInt16 shaderInt64
shaderSampledImageArrayDynamicIndexing textureCompressionBC shaderDrawParameters
bufferDeviceAddress descriptorIndexing descriptorBindingSampledImageUpdateAfterBind
descriptorBindingUpdateUnusedWhilePending descriptorBindingPartiallyBound hostQueryReset
runtimeDescriptorArray samplerMirrorClampToEdge scalarBlockLayout shaderInt8
timelineSemaphore uniformBufferStandardLayout vulkanMemoryModel computeFullSubgroups
dynamicRendering maintenance4 shaderDemoteToHelperInvocation
shaderZeroInitializeWorkgroupMemory subgroupSizeControl synchronization2 depthClipEnable
robustBufferAccess2 nullDescriptor maintenance5 maintenance6
""".split()
EXTENSIONS = """
VK_EXT_depth_clip_enable VK_EXT_robustness2 VK_KHR_load_store_op_none
VK_KHR_maintenance5 VK_KHR_maintenance6 VK_KHR_pipeline_library VK_KHR_swapchain
""".split()


def inspect(text, uuid):
    if not re.fullmatch("[0-9a-f]{32}", uuid) or not int(uuid, 16):
        raise ValueError("device UUID")
    devices = re.split(r"(?m)^GPU\d+:[ \t]*$", text)[1:]

    def field(section, key, equivalent=False):
        values = re.findall(r"(?m)^[ \t]*"+key+r"[ \t]*=[ \t]*(.*)$", section)
        if equivalent:
            values = list(set(values))  # core promotion may repeat an extension bit
        return values[0].strip() if len(values) == 1 else ""

    selected = [d for d in devices if field(d, "deviceUUID").replace("-", "").lower() == uuid]
    if len(selected) != 1:
        raise ValueError("absent or ambiguous device UUID")
    d, = selected
    info = {k: field(d, k) for k in ("deviceUUID", "deviceName", "deviceType", "vendorID",
            "deviceID", "apiVersion", "driverID", "driverName", "driverVersion", "maxPushConstantsSize")}
    errors = [k for k, v in info.items() if not v]
    if info["deviceType"] not in {"PHYSICAL_DEVICE_TYPE_"+t+"_GPU" for t in
                                   ("INTEGRATED", "DISCRETE", "VIRTUAL")} or re.search(
            "llvmpipe|lavapipe|swiftshader|software|softpipe|swrast", str(info), re.I):
        errors.append("hardware profile")
    version = re.fullmatch(r"1\.(\d+)\.(\d+) \((\d+)\)", info["apiVersion"])
    if version:
        minor, patch, raw = map(int, version.groups())
    if not version or not (3 <= minor <= 1023 and patch <= 4095 and raw == (1 << 22 | minor << 12 | patch)):
        errors.append("device Vulkan 1.3")
    queues = re.split(r"(?m)^[ \t]*queueProperties\[\d+\]:", d)[1:]
    required = {"QUEUE_GRAPHICS_BIT", "QUEUE_COMPUTE_BIT"}
    if not any(re.fullmatch("[1-9][0-9]*", field(q, "queueCount")) and
               required.issubset(field(q, "queueFlags").split(" | ")) for q in queues):
        errors.append("combined graphics/compute queue")
    extensions = set(re.findall(r"(?m)^\s*(VK_\w+)\s*: extension revision [1-9]\d*\s*$", d))
    errors.extend(sorted(set(EXTENSIONS)-extensions))
    values = {k: field(d, k, equivalent=True) for k in BITS}
    errors.extend(k+"="+(v or "unknown") for k, v in values.items() if v != "true")
    heap = ("VK_EXT_descriptor_heap" in extensions and field(d, "descriptorHeap") == "true"
            and info["driverID"] in ("DRIVER_ID_MESA_RADV", "DRIVER_ID_AMD_PROPRIETARY"))
    if not heap and not (info["maxPushConstantsSize"].isdigit() and int(info["maxPushConstantsSize"]) >= 256):
        errors.append("256 bytes push data or default usable descriptor heap")
    return dict(device=info, features=values, default_heap_candidate=heap, blockers=errors,
                hardware_verdict="NOT_ESTABLISHED")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--uuid", required=True)
    parser.add_argument("--icd", type=Path, required=True)
    parser.add_argument("--tool", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--library-path", default="")  # local diagnostic only
    a = parser.parse_args()
    dest = a.output.absolute()
    dest.mkdir(mode=0o700)
    tool = a.tool.resolve(strict=True)
    icd = a.icd.resolve(strict=True)
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=str(dest), XDG_CACHE_HOME=str(dest),
               MESA_SHADER_CACHE_DISABLE="true", VK_DRIVER_FILES=str(icd), VK_LOADER_LAYERS_DISABLE="~implicit~")
    if a.library_path:
        env["LD_LIBRARY_PATH"] = a.library_path

    def hashes():
        return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (icd, tool)}

    start = hashes()
    with (dest/"vulkaninfo.txt").open("xb") as out, (dest/"stderr.txt").open("xb") as err:
        subprocess.run([tool], cwd=dest, env=env, stdout=out, stderr=err, timeout=60, check=True)
    if start != hashes():
        raise ValueError("probe drift")
    result = inspect((dest/"vulkaninfo.txt").read_text(), a.uuid)
    result.update(inputs=start, env=env)
    (dest/"screen.json").write_text(json.dumps(result, indent=2)+"\n")
    print(result["device"], result["blockers"])
    return 1 if result["blockers"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
