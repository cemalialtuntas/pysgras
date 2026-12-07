"""Synthetic HydroGNSS files for tests and examples.

The functions write small files with the group and variable layout of the real products and with
made-up values. They need no account and no HydroGNSS data: use them to try a reader, to test code
that builds on PySGRAS, or to see the structure of a product.

Nothing here is a measurement.
"""

from __future__ import annotations

import h5py
import netCDF4
import numpy as np
import pandas as pd

from pysgras.grid.ease2 import get_grid
from pysgras.missions.hydrognss import MISSION
from pysgras.missions.hydrognss.ddm import (
    DDM_FULL_SCALE,
    DELAY_SPACING_NS,
    DOPPLER_SPACING_HZ,
    N_DELAY,
    N_DOPPLER,
)
from pysgras.missions.hydrognss.flags import BIT, any_set
from pysgras.missions.hydrognss.l1 import DATENUM_UNIX_EPOCH, load_varmap
from pysgras.missions.hydrognss.l2 import select_l2_varmap
from pysgras.schema import conform, normalize_lon

__all__ = ["DATENUM_2026_08_01", "SYNTHETIC_VERSION", "add_coherent", "make_blackbody_file", "make_ddm_file",
           "make_ddm_metadata_file", "make_direct_signal_file", "make_l1_file", "make_l2_ft_file",
           "make_l2_si_file", "make_l2_ssm_file", "make_l3_ssm_file", "random_surface", "simulate_ddms",
           "simulate_points", "simulate_ssm", "write_ddm_file", "write_l1_file", "write_l2_ssm_file"]

DATENUM_2026_08_01 = 740195.0     # MATLAB datenum of 2026-08-01 00:00 UTC, the day of the small files
"""MATLAB datenum of 2026-08-01 00:00 UTC, the day of the small generated files."""
_DN = DATENUM_2026_08_01


def make_l1_file(path, n_root=100):
    """Level 1 metadata file (``metadata_L1_merged.nc``) with three tracks of five points and two channels.

    Track 0 lies over Türkiye (active at root epochs 0-49 while the receiver is near), track 1 far away
    (active while the receiver is far), track 2 over Türkiye but never listed active.
    """
    with netCDF4.Dataset(path, "w") as nc:
        nc.setncattr("L1Merge_ProcessorVersion", "1.4.4.1")
        nc.setncattr("L1b_ProcessorVersion", "1.4.4.0")
        nc.setncattr("LowSNRThreshold", 0.5)
        nc.setncattr("VeryLowSNRThreshold", -5.0)
        nc.createDimension("epoch", n_root)
        lat = np.where(np.arange(n_root) < 50, 39.0, -40.0)
        lon = np.where(np.arange(n_root) < 50, 32.0, 150.0)
        nc.createVariable("ReceiverSubSatLatitude", "f8", ("epoch",))[:] = lat
        nc.createVariable("ReceiverSubSatLongitude", "f8", ("epoch",))[:] = lon
        at0 = np.where(np.arange(n_root) < 50, 0, 1)
        nc.createVariable("ActiveTracks0", "i4", ("epoch",))[:] = at0
        for k in range(1, 8):
            nc.createVariable(f"ActiveTracks{k}", "i4", ("epoch",))[:] = -1
        nc.createVariable("IntegrationMidPointTime", "f8", ("epoch",))[:] = _DN + np.arange(
            n_root) / 86400.0
        nc.createVariable("IntegrationMidPointTimeGPSWeeks", "i2", ("epoch",))[:] = 2429
        nc.createVariable("IntegrationMidPointTimeInGPSSeconds", "f8", ("epoch",))[:] = 518418.0

        for k, (lat0, lon0) in enumerate([(38.0, 30.0), (-40.0, 150.0), (38.5, 31.0)]):
            tg = nc.createGroup(f"{k:06d}")
            tg.createDimension("ddm", 5)
            tg.setncattr("TrackID", k)
            tg.setncattr("PRN", 7 + k)
            tg.setncattr("SVN", 200 + k)
            tg.setncattr("GNSSConstellation", 2)
            tg.createVariable("IntegrationMidPointTime", "f8", ("ddm",))[:] = (
                _DN + (3600.0 + np.arange(5)) / 86400.0)
            tg.createVariable("SpecularPointLat", "f4", ("ddm",))[:] = lat0 + 0.01 * np.arange(5)
            tg.createVariable("SpecularPointLon", "f4", ("ddm",))[:] = lon0 + 0.01 * np.arange(5)
            tg.createVariable("SPIncidenceAngle", "f4", ("ddm",))[:] = 30.0
            tg.createVariable("CoastProximity", "f4", ("ddm",))[:] = 50.0
            for ch, (sig, pol) in enumerate([("Galileo_E1", "LHCP"), ("Galileo_E5", "RHCP")]):
                cg = tg.createGroup(f"Channel{ch}")
                cg.setncattr("ChannelID", ch + 1)
                cg.setncattr("SignalFrequency", sig)
                cg.setncattr("SignalPolarisation", pol)
                ig = cg.createGroup("Incoherent")
                ig.createVariable("ReflectionCoefficientAtSP", "f8", ("ddm",))[:] = -10.0 - ch
                ig.createVariable("ReflectionCoefficientAtSP_CM2", "f4", ("ddm",))[:] = -11.0 - ch
                ig.createVariable("Sigma0", "f8", ("ddm",))[:] = 5.0
                ig.createVariable("DDMSNRAtPeakSingleDDM", "f8", ("ddm",))[:] = 6.0
                ig.createVariable("RFInterferenceFlag", "u1", ("ddm",))[:] = [0, 0, 1, 0, 0]
                ig.createVariable("QC_pass_flag", "i1", ("ddm",))[:] = [1, 1, 1, 1, 0]
                ig.createVariable("SystemGainSourceFlagNadir", "u1", ("ddm",))[:] = [0, 1, 0, 0, 0]
                ig.createVariable("DDMPeakOffsetDistance", "u2", ("ddm",))[:] = [0, 2, 4, 14, 1]


def add_coherent(path, cc_version="2.1.8.7"):
    """Add the coherent-channel groups to a file of ``make_l1_file``.

    25 Hz samples for tracks 0 and 1 (two channels each) inside the box (25.5, 35.7, 45.0, 42.2). Track 1
    lies far away at 1 Hz, but its 25 Hz samples run into the box, as in L1B-CC 2.1.7.2. Track 0 channel 0
    has the extra variables of 1.4.4.1.
    """
    with netCDF4.Dataset(path, "a") as nc:
        nc.setncattr("L1B_CC_ProcessorVersion", cc_version)
        for k, (lat0, lon0) in ((0, (38.0, 30.0)), (1, (38.0, 33.0))):
            tg = nc[f"{k:06d}"]
            for ch in range(2):
                cg = tg[f"Channel{ch}"]
                cc = cg.createGroup("Coherent")
                cc.createVariable("PercentageCoherenceCoefficient", "f4", ("ddm",))[:] = 0.2   # 1 Hz
                cc.setncattr("CoherentIntegrationTime", 4.0)
                cc.setncattr("SamplingFrequencyHz", 53000000)
                cc.createDimension("cc", 125)
                i = np.arange(125)
                cc.createVariable("Time_CoherentInt", "f8", ("cc",))[:] = (
                    _DN + (3600.0 + i * 0.04) / 86400.0)
                cc.createVariable("Latitudes_CoherentInt", "f4", ("cc",))[:] = lat0 + 0.0004 * i
                cc.createVariable("Longitudes_CoherentInt", "f4", ("cc",))[:] = lon0 + 0.0004 * i
                cc.createVariable("Incidence_CoherentInt", "f4", ("cc",))[:] = 30.0
                coef = np.where(i % 5 == 0, 0.8, 0.3).astype("f4")
                cc.createVariable("CoherenceCoefficient", "f4", ("cc",))[:] = coef
                cc.createVariable("WF_CoherenceFlag", "i2", ("cc",))[:] = (coef >= 0.6).astype("i2")
                cc.createVariable("NormalizedAmplitude", "f4", ("cc",))[:] = 0.5
                cc.createVariable("HighSamplingRateReflectivity", "f4", ("cc",))[:] = -10.0 - ch
                if k == 0 and ch == 0:
                    cc.createVariable("SelectedLag", "i2", ("cc",))[:] = 1
                    cc.createVariable("LowOverallQuality", "u1", ("cc",))[:] = (i < 25).astype("u1")
        # move the 1 Hz path of track 1 far away (the 25 Hz samples stay in BOX)
        nc["000001"]["SpecularPointLat"][:] = -40.0
        nc["000001"]["SpecularPointLon"][:] = 150.0


def make_ddm_file(path):
    """Delay-Doppler map file with one track (``000003``) and one channel: six maps of 52 delay rows and 20
    Doppler columns, the peak growing from map to map.
    """
    with netCDF4.Dataset(path, "w") as nc:
        tg = nc.createGroup("000003")
        cg = tg.createGroup("Channel0")
        cg.setncattr("SignalFrequency", "GPS_L1")
        cg.setncattr("SignalPolarisation", "LHCP")
        ig = cg.createGroup("Incoherent")
        ig.setncattr("DelayResolution", 226.4)
        for name, n in (("time", 6), ("delay", 52), ("doppler", 20)):
            ig.createDimension(name, n)
        t = ig.createVariable("IntegrationMidPointTime", "f8", ("time",))
        t[:] = _DN + (100 + np.arange(6)) / 86400.0
        v = ig.createVariable("DDM", "f4", ("time", "delay", "doppler"))
        data = np.ones((6, 52, 20), dtype="f4") * 100
        data[:, 25, 10] = 100 + 10 * np.arange(6)
        v[:] = data


def make_ddm_metadata_file(path):
    """Merged metadata for the same track/channel: scaling, tracking attributes, range offset."""
    with netCDF4.Dataset(path, "w") as nc:
        tg = nc.createGroup("000003")
        tg.createDimension("ddm", 6)
        tg.createVariable("IntegrationMidPointTime", "f8", ("ddm",))[:] = _DN + (100 + np.arange(6)) / 86400.0
        tg.createVariable("SpecularPathRangeOffset", "f8", ("ddm",))[:] = [0, 0, 226.4, 0, 0, 0]
        cg = tg.createGroup("Channel0")
        cg.setncattr("SignalFrequency", "GPS_L1")
        cg.setncattr("SignalPolarisation", "LHCP")
        cg.setncattr("SamplingFrequency", 53e6)
        ig = cg.createGroup("Incoherent")
        for k, v in (("DelayResolution", 226.4), ("DopplerResolution", 125.0),
                     ("TrackingOffsetDelayInPixels", 25.2), ("TrackingOffsetDopplerHz", -64.0)):
            ig.setncattr(k, v)
        ig.createVariable("IntegrationMidPointTime", "f8", ("ddm",))[:] = _DN + (100 + np.arange(6)) / 86400.0
        ig.createVariable("DDMOutputNumericalScaling", "f8", ("ddm",))[:] = 65535.0 * (1 + np.arange(6))


def make_direct_signal_file(path, n_sec=4, optional=True):
    """Level 1a direct-signal power file: ``n_sec`` seconds with two transmitters each.

    ``optional`` adds a variable that only the newer processor versions write.
    """
    with h5py.File(path, "w") as f:
        f.attrs["Name"] = "Direct Signal Power Results ZenithL5E5"
        f.attrs["L1a_ProcessorVersion"] = "1.4.4.0"
        t = np.repeat(_DN + (3600.0 + np.arange(n_sec)) / 86400.0, 2)
        f["DateTime"] = t
        f["PRN"] = np.tile(np.array([7, 7], "u2"), n_sec)          # same PRN, GPS and Galileo
        f["SVN"] = np.tile(np.array([48, 207], "u2"), n_sec)
        f["SignalPower"] = np.full(t.size, 6e7)
        f["NoisePower"] = np.full(t.size, 2.5e6)
        f["AntennaTemperature"] = np.full(t.size, 800.0)
        f["RxTemperature"] = np.full(t.size, 72.0)
        f["InternalTemperatures2"] = np.full(t.size, 17.0, "f4")
        f["ReceiverPositionX"] = np.full(t.size, 7e6)              # not mapped: only with all_vars
        if optional:
            f["TxModifiedYawSteeringFlag"] = np.zeros(t.size, "u1")


def make_blackbody_file(path, fe=4):
    """Level 1a blackbody file of front end ``fe``: eight maps in two bursts."""
    with h5py.File(path, "w") as f:
        f.attrs["BlackbodyType"] = np.array([fe], "u4")
        f.attrs["L1a_ProcessorVersion"] = "1.4.3.0"
        sec = np.r_[0, 1, 2, 3, 600, 601, 602, 603]                # two bursts
        f["IntegrationMidPointTime"] = _DN + (3600.0 + sec) / 86400.0
        rng = np.random.default_rng(0)
        ddm = rng.integers(20000, 60000, size=(sec.size, 20, 52)).astype("u2")
        ddm[:, 0, 0] = 65535
        f["DDM"] = ddm
        scale = np.full(sec.size, 18000.0)
        f["DDMOutputNumericalScaling"] = scale
        f["DDMPixelValueNoiseWholeDDM"] = (ddm / 65535.0 * scale[:, None, None]).mean(axis=(1, 2))
        f["FrontEnd"] = np.full(sec.size, fe, "i2")
        f["PRN"] = np.ones(sec.size, "u2")
        f["LNATemperature"] = np.full(sec.size, 9.0, "f4")


def make_l2_ssm_file(path, version="3.6"):
    """Level 2 soil-moisture file with two tracks of five points.

    ``version`` is the processor version: ``3.6``, or ``3.7`` with the extra quality flag and fill values.
    """
    with h5py.File(path, "w") as f:
        f.attrs["L2_ProcessorName"] = "Soil Moisture Algorithm from ReflecTometry (SMART)"
        f.attrs["L2_ProcessorVersion"] = version
        f.attrs["L1Merge_ProcessorVersion"] = "1.4.4.1"
        f.attrs["Satellite"] = "HydroGNSS-1"
        f.attrs["DataTag"] = "2026-08\\01\\H06_09/08/2026 08:42:16"
        for i, (lat0, signal) in enumerate([(39.0, "GPS"), (-40.0, "Galileo")]):
            g = f.create_group(f"{i:06d}")
            g.attrs["Signal"] = signal
            n = 5
            g["DataLatitude"] = lat0 + np.arange(n) * 0.2
            g["DataLongitude"] = np.array([30.0, 30.5, 31.0, 181.0, 32.0])  # 181 -> -179
            g["ObservationMidPointTime"] = _DN + 0.25 + np.arange(n) / 86400.0
            g["SoilMoisture"] = np.array([10.0, np.nan, 25.0, 50.0, np.nan])
            g["Uncertainty"] = np.full(n, 0.5)
            g["Reflectivity_LHCP_dB"] = np.array([-20.0, np.nan, -18.0, -15.0, np.nan])
            g["Reflectivity_RHCP_dB"] = np.full(n, np.nan)
            g["NumIntegratedSPs_LHCP"] = np.array([3, 0, 2, 1, 0], dtype="int16")
            g["NumIntegratedSPs_RHCP"] = np.zeros(n, dtype="int16")
            g["AboveGroundBiomass"] = np.full(n, 10.0)
            g["DEM_elevation"] = np.full(n, 100.0)
            g["DEM_slope"] = np.full(n, 0.1)
            g["LandUseLandCover"] = np.array([10.0, 210.0, 130.0, 10.0, 210.0])
            q = g.create_dataset("SSMQuality", data=np.array([4097, 0, 16385, 1025, 0], dtype="uint32"))
            g["SoilMoistureMap"] = np.zeros((3, 4))
            g["StringLength"] = np.zeros(30, dtype="f4")
            if version.startswith("3.7"):
                q.attrs["_FillValue"] = np.uint32(4294967295)
                g["NumIntegratedSPs_LHCP5"] = np.zeros(n, dtype="int16")
                qf = np.array([0, 4294967295, 1, 0, 4294967295], dtype="uint32")
                g.create_dataset("QualityFlag", data=qf)
                del g["SSMQuality"]
                qq = g.create_dataset("SSMQuality", data=np.array([4096, 4294967295, 69632, 4096, 4294967295],
                                                                   dtype="uint32"))
                qq.attrs["_FillValue"] = np.uint32(4294967295)


def make_l2_ft_file(path):
    """Level 2 freeze and thaw file with two tracks of four points, the first with the L5 variables."""
    with h5py.File(path, "w") as f:
        f.attrs["L2 FT ProcessorName"] = "HydroGNSS L2 Soil freeze and thaw processor"
        f.attrs["L2 FT ProcessorVersion"] = "v6.2.0"
        f.attrs["L1Merge ProcessorVersion"] = "1.4.4.1"
        f.attrs["Source Number"] = 2
        f.attrs["FileIDCode"] = "2026-10\\01\\H00"
        for i, l5 in enumerate([True, False]):
            g = f.create_group(f"{i:06d}")
            n = 4
            g["SpecularPointLat"] = np.array([60.0, 61.0, 62.0, 63.0])
            g["SpecularPointLon"] = np.array([20.0, 21.0, 22.0, 23.0])
            g["IntegrationMidPointTime"] = _DN + np.arange(n) / 86400.0
            g["FTTrack"] = np.zeros(n, dtype="f4")
            g["FreezeThawState"] = np.array([1, 3, 255, 7], dtype="uint8")
            for v in ("LowOverallQuality", "LowSNR", "VeryLowSNR", "LowAGSP"):
                g[v] = np.array([0, 1, 1, 0], dtype="uint8")
                if l5:
                    g[v + "ChannelL5E5"] = np.array([1, 1, 0, 0], dtype="uint8")
            if l5:
                g["FreezeThawStateChannelL5E5"] = np.array([255, 1, 3, 255], dtype="uint8")


def make_l2_si_file(path, version="4.0.1.0"):
    """Level 2 surface inundation file with two tracks, each with the 1 Hz and the 25 Hz table; the second
    track has empty retrieval arrays, as real files do.
    """
    with h5py.File(path, "w") as f:
        f.attrs["L2OP_SI_ProcessorName"] = "HydroGNSS-IEEC_L2OP_SI"
        f.attrs["L2OP_SI_ProcessorVersion"] = version
        f.attrs["SourceNumber"] = 1
        f.attrs["FileIDCode"] = "2026-08\\01\\H06"
        for i in range(2):
            g = f.create_group(f"{i:06d}")
            g.attrs["PRN"] = 10 + i
            g.attrs["GNSSConstellation"] = [0, 2][i]
            lo = g.create_group("Low_Resolution")
            lo["SpecularPointLat"] = np.array([10.0, 11.0, 12.0], dtype="f4")
            lo["SpecularPointLon"] = np.array([20.0, 21.0, 22.0], dtype="f4")
            lo["IntegrationMidPointTime"] = _DN + np.arange(3) / 86400.0
            lo["DDMPeakOffsetDistance"] = np.array([0, 1, 3], dtype="uint16")
            if i == 0:
                lo["WaterFlagIncoherent"] = np.array([0, 1, 9999], dtype="uint16")
                lo["WaterProbabilityIncoherent"] = np.array([0.1, 0.9, 9999.0], dtype="f4")
                lo["SIOverallQualityFlags"] = np.array([0, 1, 9999], dtype="uint16")
            else:  # empty arrays as in real files
                for v in ("WaterFlagIncoherent", "SIOverallQualityFlags"):
                    lo.create_dataset(v, shape=(0,), dtype="uint16")
                lo.create_dataset("WaterProbabilityIncoherent", shape=(0,), dtype="f4")
            hi = g.create_group("High_Resolution")
            hi["Latitudes_CoherentInt"] = np.array([10.0, 10.1, -14000.0, 10.3], dtype="f4")
            hi["Longitudes_CoherentInt"] = np.array([20.0, 20.1, 20.2, 20.3], dtype="f4")
            hi["Time_CoherentInt"] = _DN + np.arange(4) / 86400.0 / 25
            hi["WaterFlagCoherent"] = np.array([1, 0, 0, 9999], dtype="uint16")
            hi["WaterProbabilityCoherent"] = np.array([0.8, 0.2, 0.1, 9999.0], dtype="f4")
            hi["SIOverallQualityFlagsCoherent"] = np.array([0, 1, 0, 0], dtype="uint16")


def make_l3_ssm_file(path, version="3.7"):
    """Level 3 soil-moisture file with three cells of the 25 km grid.

    Returns the row and column offsets of the crop and the cells as (row, column, value).
    """
    g25 = get_grid("ease2-25km")
    r0, c0 = 100, 700                     # crop offsets (0-based)
    m = np.full((3, 4), np.nan)
    cells = [(0, 1, 20.0), (1, 3, 35.0), (2, 0, 10.0)]   # row-major order
    for r, c, v in cells:
        m[r, c] = v
    lon, lat = g25.cell_center(np.array([(r0 + r) * g25.ncols + c0 + c for r, c, _ in cells]))
    with h5py.File(path, "w") as f:
        f.attrs["L3_ProcessorName"] = "Soil Moisture Algorithm from ReflecTometry (SMART)"
        f.attrs["L3_ProcessorVersion"] = version
        f.attrs["NameOfSatellites"] = "HydroGNSS-1,HydroGNSS-2"
        f.attrs["FirstTimeStamp"] = "31-Jul-2026 21:00:00"
        f.attrs["LastTimeStamp"] = "01-Aug-2026 21:00:00"
        g = f.create_group("000000")
        g.attrs["TopLeftColumn"] = np.array([r0 + 1.0])  # swapped in L3
        g.attrs["TopLeftRow"] = np.array([c0 + 1.0])
        g["SoilMoistureMap"] = m
        g["SoilMoisture"] = np.array([v for _, _, v in cells])
        g["DataMeanLatitude"] = lat
        g["DataMeanLongitude"] = lon
        g["MeanObservationTime"] = np.full(3, _DN + 0.5)
        g["Uncertainty"] = np.full(3, 9.969209968386869e36)
        for v in ("Reflectivity_LHCP_dB", "Reflectivity_RHCP_dB", "AboveGroundBiomass", "DEM_elevation",
                  "DEM_slope", "LandUseLandCover"):
            g[v] = np.full(3, 1.0)
        for v in ("NumIntegratedSPs_LHCP", "NumIntegratedSPs_RHCP", "NumIntegratedSPs_LHCP5"):
            g[v] = np.ones(3, dtype="int16")
        g["QualityFlag"] = np.array([0, 1, 0], dtype="uint32")
        g["SSMQuality"] = np.array([4096, 69632, 4096], dtype="uint32")
    return r0, c0, cells


# ---------------------------------------------------------------- simulator --
# An illustrative model with round numbers. It gives tables and files that look like HydroGNSS
# products and behave like them in the package; it does not describe the instrument or the surface.

SYNTHETIC_VERSION = "synthetic-1"      # product version of simulated data (a real one looks like 1.4.4.1)
"""Product version written into simulated files (a real one looks like 1.4.4.1)."""

_EARTH_KM = 6371.0
_ORBIT_KM = 550.0
_INCLINATION = np.radians(97.4)
_PERIOD_S = 5730.0
_EARTH_RATE = 7.2921159e-5             # rad/s
_NODE_RATE = 2 * np.pi / (365.2422 * 86400.0)
_CHANNELS = (("L1", "LHCP"), ("L1", "RHCP"), ("L5", "LHCP"), ("L5", "RHCP"))   # front ends 0 to 3
_THRESHOLDS = {"LowSNRThreshold": 0.5, "VeryLowSNRThreshold": -5.0, "LowAGSPThreshold": 5.0}
_SYSTEM_CODE = {"GPS": 0, "Galileo": 2}
_WATER, _SURFACE_CLASSES = 210, ((0.05, 200), (0.10, 120), (0.16, 130), (0.24, 10), (9.0, 50))
_SEA_DB, _LAKE_DB = -27.0, -7.0        # reflectivity of the sea and of inland water
_LAND_DB, _LAND_DB_PER = -26.0, 34.0   # reflectivity of land: _LAND_DB + _LAND_DB_PER x soil moisture
_SNR_DB = 20.0                         # SNR = reflectivity + antenna gain + this


def _waves(seed: int, n: int = 10, km: tuple[float, float] = (600.0, 3500.0)):
    """A smooth field on the sphere: the sum of ``n`` plane waves in space, values of about -1 to 1.

    The waves run in random directions of three-dimensional space and are evaluated at the points of
    the sphere, so the field has no seam, no pole and no preferred direction on a map. Long waves
    weigh more.
    """
    rng = np.random.default_rng(seed)
    length = rng.uniform(*km, n)
    direction = rng.normal(size=(n, 3))
    direction /= np.linalg.norm(direction, axis=1, keepdims=True)
    phase = rng.uniform(0, 2 * np.pi, n)
    weight = np.sqrt(length / length.mean())
    k = 2 * np.pi / length[:, None] * direction

    def field(lat, lon):
        lat, lon = np.broadcast_arrays(np.radians(np.asarray(lat, dtype="float64")),
                                       np.radians(np.asarray(lon, dtype="float64")))
        x, y, z = (_EARTH_KM * np.cos(lat) * np.cos(lon), _EARTH_KM * np.cos(lat) * np.sin(lon),
                   _EARTH_KM * np.sin(lat))
        total = np.zeros(lat.shape)
        for (a, b, c), p, w in zip(k, phase, weight, strict=True):
            total += w * np.cos(a * x + b * y + c * z + p)
        return total / np.sqrt((weight ** 2).sum() / 2.0) / 2.0

    return field


def random_surface(seed: int = 0):
    """An invented surface: ``surface(lat, lon)`` gives 0 for sea, 1 for land and 2 for inland water.

    The coasts come from a smooth random field, so they match no real coast. Pass your own function
    with the same result to ``simulate_points`` for real coast lines.
    """
    shape, lakes = _waves(seed + 11), _waves(seed + 12, km=(150.0, 600.0))

    def surface(lat, lon):
        land = shape(lat, lon) > 0.0
        water = land & (lakes(lat, lon) > 0.85)
        return np.where(water, 2, land.astype(int))

    return surface


def _coast_distance(surface, bbox, step: float = 0.25, margin: float = 4.0):
    """``coast_km(lat, lon)``: distance to the nearest sea or land cell of the other kind on a coarse grid;
    negative over land, positive over the sea, as in the Level 1 files."""
    lon0, lat0, lon1, lat1 = bbox
    lats = np.arange(max(lat0 - margin, -89.0), min(lat1 + margin, 89.0) + step / 2, step)
    lons = np.arange(lon0 - margin, lon1 + margin + step / 2, step)
    glon, glat = np.meshgrid(lons, lats)
    sea = surface(glat, glon) == 0
    edge = np.zeros_like(sea)
    edge[:-1] |= sea[:-1] != sea[1:]
    edge[1:] |= sea[:-1] != sea[1:]
    edge[:, :-1] |= sea[:, :-1] != sea[:, 1:]
    edge[:, 1:] |= sea[:, :-1] != sea[:, 1:]
    dist = np.full(sea.shape, 2000.0)
    if edge.any():
        ex = np.radians(glon[edge]) * np.cos(np.radians(glat[edge]))
        ey = np.radians(glat[edge])
        cx, cy = (np.radians(glon) * np.cos(np.radians(glat))).ravel(), np.radians(glat).ravel()
        best = np.full(cx.size, np.inf)
        for k in range(0, ex.size, 256):
            d = np.hypot(cx[:, None] - ex[None, k:k + 256], cy[:, None] - ey[None, k:k + 256]).min(axis=1)
            best = np.minimum(best, d)
        dist = (best * _EARTH_KM).reshape(sea.shape)
    signed = np.where(sea, dist, -dist)

    def coast_km(lat, lon):
        i = np.clip(np.rint((np.asarray(lat) - lats[0]) / step).astype(int), 0, lats.size - 1)
        j = np.clip(np.rint((normalize_lon(lon) - lons[0]) / step).astype(int), 0, lons.size - 1)
        return signed[i, j]

    return coast_km


def _subsatellite(t: np.ndarray, sat: int) -> tuple[np.ndarray, np.ndarray]:
    """Latitude and longitude under a satellite on a circular orbit; ``t`` in seconds since 2026-01-01."""
    u = 2 * np.pi * t / _PERIOD_S + (np.pi if sat == 2 else 0.0)
    lat = np.arcsin(np.sin(_INCLINATION) * np.sin(u))
    lon = 0.3 + _NODE_RATE * t + np.arctan2(np.cos(_INCLINATION) * np.sin(u), np.cos(u)) - _EARTH_RATE * t
    return np.degrees(lat), normalize_lon(np.degrees(lon))


def _destination(lat, lon, bearing, km):
    """Point at a distance and bearing from a start point on the sphere (degrees in and out)."""
    p, b, d = np.radians(lat), np.radians(bearing), km / _EARTH_KM
    lat2 = np.arcsin(np.sin(p) * np.cos(d) + np.cos(p) * np.sin(d) * np.cos(b))
    lon2 = np.radians(lon) + np.arctan2(np.sin(b) * np.sin(d) * np.cos(p),
                                        np.cos(d) - np.sin(p) * np.sin(lat2))
    return np.degrees(lat2), normalize_lon(np.degrees(lon2))


def _granule_ids(time: pd.DatetimeIndex, sat: int) -> np.ndarray:
    centre = (time + pd.Timedelta(hours=3)).floor("6h")
    return ("HG" + str(sat) + "_L1_" + centre.strftime("%Y%m%d") + "_H" + centre.strftime("%H")).to_numpy()


def simulate_points(bbox, start, end, *, sats=(1, 2), slots: int = 6, channels=(0, 1, 2, 3), seed: int = 0,
                    surface=None, clip: bool = True) -> pd.DataFrame:
    """Invented Level 1 points over a box and a period, in the canonical table with the extra columns.

    Two satellites fly a circular orbit; each follows ``slots`` reflections at a time, at changing angles
    off its ground track, one point per second and front end (``channels``: 0 L1 LHCP, 1 L1 RHCP,
    2 L5 LHCP, 3 L5 RHCP). ``surface(lat, lon)`` tells sea (0), land (1) and inland water (2); the
    default is ``random_surface(seed)``. Reflectivity is high over inland water, lowest over the sea and,
    over land, follows a smooth invented soil-moisture field, so tracks show a step at a coast; SNR,
    antenna gain and the quality flags follow from it. ``end`` is the last day (inclusive).
    ``clip=False`` keeps the parts of the tracks outside the box. The same arguments give the same table.

    The numbers are round values chosen for the examples. They are not measurements and not a model of
    the instrument: use the table to try the package, never to draw conclusions about the Earth.
    """
    box = tuple(float(v) for v in bbox)
    surface = surface or random_surface(seed)
    coast = _coast_distance(surface, box)
    moisture_field = _waves(seed + 1, n=24, km=(300.0, 2500.0))
    wind_field, height_field = _waves(seed + 2), _waves(seed + 3)
    rng = np.random.default_rng(seed)
    t0 = pd.Timestamp(start, tz="UTC").normalize()
    t1 = pd.Timestamp(end, tz="UTC").normalize() + pd.Timedelta(days=1)
    origin = pd.Timestamp("2026-01-01", tz="UTC")
    seconds = np.arange(int((t0 - origin).total_seconds()), int((t1 - origin).total_seconds()))
    reach = 11.0                                              # degrees around the box where tracks start
    parts = []
    for sat in sats:
        lat_r, lon_r = _subsatellite(seconds.astype("float64"), sat)
        near = ((lat_r > box[1] - reach) & (lat_r < box[3] + reach)
                & (lon_r > box[0] - reach) & (lon_r < box[2] + reach))
        idx = np.nonzero(near)[0]
        if idx.size == 0:
            continue
        passes = np.split(idx, np.nonzero(np.diff(idx) > 1)[0] + 1)
        for p in passes:
            if p.size < 30:
                continue
            north = np.gradient(lat_r[p])
            east = np.gradient(np.unwrap(np.radians(lon_r[p]))) * np.cos(np.radians(lat_r[p]))
            heading = np.degrees(np.arctan2(east, np.radians(north)))
            for _slot in range(slots):
                a = 0
                while a < p.size:
                    n = int(min(rng.integers(180, 600), p.size - a))
                    k = np.arange(n)
                    inc = np.clip(rng.uniform(8, 58) + rng.uniform(-12, 12) * k / max(n - 1, 1), 3.0, 62.0)
                    side = rng.uniform(0, 360) + rng.uniform(-40, 40) * k / max(n - 1, 1)
                    lat, lon = _destination(lat_r[p[a:a + n]], lon_r[p[a:a + n]], heading[a:a + n] + side,
                                            _ORBIT_KM * np.tan(np.radians(inc)))
                    system = "GPS" if rng.random() < 0.6 else "Galileo"
                    parts.append({"sat": sat, "second": seconds[p[a:a + n]], "sp_lat": np.round(lat, 5),
                                  "sp_lon": np.round(lon, 5), "inc_angle": np.round(inc, 2),
                                  "gnss_system": system,
                                  "prn": int(rng.integers(1, 33 if system == "GPS" else 37)),
                                  "eirp": round(float(rng.normal(29.0, 0.8)), 2)})
                    a += n
    frames = []
    counters: dict[tuple, int] = {}
    for part in parts:
        time = origin + pd.to_timedelta(part["second"], unit="s")
        gid = _granule_ids(pd.DatetimeIndex(time), part["sat"])
        for g in pd.unique(gid):                      # a track that crosses a granule limit is split
            m = gid == g
            counters[(part["sat"], g)] = counters.get((part["sat"], g), 0) + 1
            frames.append(pd.DataFrame({
                "time": time[m], "sat_id": f"HG{part['sat']}", "granule_id": g,
                "track_id": np.int32(counters[(part["sat"], g)]), "gnss_system": part["gnss_system"],
                "prn": np.int16(part["prn"]), "sp_lat": part["sp_lat"][m], "sp_lon": part["sp_lon"][m],
                "inc_angle": part["inc_angle"][m], "eirp_dbm": part["eirp"] + np.zeros(int(m.sum())),
            }))
    if not frames:
        return conform(pd.DataFrame())
    pts = pd.concat(frames, ignore_index=True)
    if clip:
        inside = ((pts["sp_lat"] >= box[1]) & (pts["sp_lat"] <= box[3])
                  & (pts["sp_lon"] >= box[0]) & (pts["sp_lon"] <= box[2]))
        pts = pts[inside].reset_index(drop=True)
    lat, lon = pts["sp_lat"].to_numpy(), pts["sp_lon"].to_numpy()
    kind = np.asarray(surface(lat, lon))
    sea, lake, land = kind == 0, kind == 2, kind == 1
    day = (pts["time"] - t0).dt.total_seconds().to_numpy() / 86400.0
    moisture = 0.13 + 0.09 * moisture_field(lat, lon) + 0.02 * np.sin(day / 5.0 + lon / 9.0)
    moisture = np.clip(moisture, 0.02, 0.45)
    inc = pts["inc_angle"].to_numpy()
    n = len(pts)
    base = np.where(sea, _SEA_DB + 1.5 * wind_field(lat, lon),
                    np.where(lake, _LAKE_DB, _LAND_DB + _LAND_DB_PER * moisture))
    base = base - 0.03 * (inc - 30.0)
    gain0 = 13.0 - 9.0 * (inc / 60.0) ** 2
    codes = np.full(n, _WATER, dtype="uint32")
    for limit, code in reversed(_SURFACE_CLASSES):
        codes[land & (moisture < limit)] = code
    common = {
        "mission": MISSION, "product_version": SYNTHETIC_VERSION,
        "land_type": codes, "snow_ice": np.where(land, 2, 1).astype("uint32"),
        "coast_km": np.round(coast(lat, lon), 1),
        "reflection_height": np.round(np.where(land, 150.0 + 125.0 * (height_field(lat, lon) + 1.0), 0.0), 1),
        "svn": (np.where(pts["gnss_system"] == "GPS", 40, 200) + pts["prn"].to_numpy()).astype("int64"),
    }
    out = []
    for ch in channels:
        signal, pol = _CHANNELS[ch]
        crhc = np.where(sea, -12.0, np.where(lake, -14.0, -7.0)) if pol == "RHCP" else 0.0
        # values are kept to the second decimal, as stored products are, which also keeps the tables small
        refl = np.round(base + crhc + (-0.8 if signal == "L5" else 0.0)
                        + rng.normal(0, np.where(sea, 1.2, 2.0), n), 2)
        gain = np.round(gain0 + rng.normal(0, 0.4, n), 2)
        snr = np.round(refl + gain + _SNR_DB + rng.normal(0, 1.0, n), 2)
        first = signal == "L1" and pol == "LHCP"
        rfi, px_rfi, px_ca = rng.random(n) < 0.01, rng.random(n) < 0.01, rng.random(n) < 0.005
        bits = {
            "low_snr": snr < _THRESHOLDS["LowSNRThreshold"],
            "very_low_snr": snr < _THRESHOLDS["VeryLowSNRThreshold"],
            "low_agsp": gain < _THRESHOLDS["LowAGSPThreshold"], "rfi": rfi,
            "direct_signal_in_ddm": rng.random(n) < 0.005, "high_noise_kurtosis": rng.random(n) < 0.01,
            "px_rfi": px_rfi & first, "px_correlator_anomaly": px_ca & first,
            "px_qc_fail": (px_rfi | px_ca) if first else np.ones(n, dtype=bool),
            "psr_bad": rng.random(n) < 0.3, "gain_estimate": rng.random(n) < 0.05,
        }
        bits["low_quality"] = bits["very_low_snr"] | rfi
        q = np.zeros(n, dtype=np.uint64)
        for name, hit in bits.items():
            q |= hit.astype(np.uint64) << np.uint64(BIT[name])
        noise = np.round(rng.normal(9000.0, 300.0, n), 0)
        offset = np.where(sea, 31.0, 23.0)
        frame = pts.assign(
            **common, channel=np.int16(ch), signal=signal, pol=pol, channel_id=np.int64(ch + 1),
            reflectivity=refl, nbrcs=np.round(refl + offset + rng.normal(0, 1.0, n), 2), snr=snr,
            coherence=np.round(np.where(lake, 4.0 + rng.normal(0, 0.8, n),
                                        1.1 + np.abs(rng.normal(0, 0.2, n))), 2),
            coherency=np.where(lake, 1, 0).astype("int16"),
            reflectivity_px=np.round(refl + rng.normal(0, 0.5, n), 2) if first else np.full(n, np.nan),
            nbrcs_px=np.round(refl + offset + rng.normal(0, 0.5, n), 2) if first else np.full(n, np.nan),
            antenna_gain_db=gain, reflected_power_db=np.round(-150.0 + refl + rng.normal(0, 0.5, n), 2),
            noise_mean=noise, noise_pixel=np.round(noise / 1040.0, 2),
            noise_kurtosis=np.round(rng.normal(3.0, 0.15, n), 2),
            ant_temp_nadir=np.round(np.where(sea, 150.0, 270.0) + rng.normal(0, 10.0, n), 1),
            psr_peak_offset=rng.integers(0, 3, n).astype("uint16"),
            coherent_fraction=np.round(np.clip(np.where(lake, 0.8, np.where(sea, 0.02, 0.10))
                                               + rng.normal(0, 0.03, n), 0, 1), 2),
            qflags=q,
        )
        out.append(frame)
    order = ["sat_id", "granule_id", "track_id", "channel", "time"]
    return conform(pd.concat(out, ignore_index=True).sort_values(order).reset_index(drop=True))


def _datenum(time) -> np.ndarray:
    t = pd.DatetimeIndex(time)
    t = t.tz_localize("UTC") if t.tz is None else t.tz_convert("UTC")
    return t.as_unit("ns").asi8 / 86400e9 + DATENUM_UNIX_EPOCH


def _nc_type(values: np.ndarray) -> str:
    kind, size = values.dtype.kind, values.dtype.itemsize
    if kind == "f":
        return "f8"
    if kind == "b":
        return "u1"
    return f"{'u' if kind == 'u' else 'i'}{min(size, 4)}"


def write_l1_file(path, points: pd.DataFrame, *, attrs: dict | None = None,
                  ddm_scaling: dict | None = None) -> None:
    """Write the points of one granule as a Level 1 metadata file (``metadata_L1_merged.nc``).

    The reverse of ``read_l1``: one group per track, one group per front end, the variables and flag
    variables of the packaged variable map, and the root variables that the track screening uses. Each
    track must have the same epochs on all its front ends. ``read_l1`` on the file gives the table back.
    The file says in its attributes that it is synthetic; ``attrs`` adds or replaces root attributes.
    ``ddm_scaling`` maps (track, front end) to the scaling values of ``simulate_ddms``, for a file that
    goes with a delay-Doppler map file.
    """
    vm = load_varmap()
    pts = points.sort_values(["track_id", "channel", "time"]).reset_index(drop=True)
    root = {vm["version_attr"]: SYNTHETIC_VERSION, **_THRESHOLDS,
            "Comment": "Synthetic file written by pysgras.testing. Not a measurement.", **(attrs or {})}
    tvar = vm["time"]["var"]
    with netCDF4.Dataset(path, "w") as nc:
        for k, v in root.items():
            nc.setncattr(k, v)
        first = pts[pts["channel"] == pts["channel"].min()]
        epochs = first.groupby("time", sort=True).agg(lat=("sp_lat", "mean"), lon=("sp_lon", "mean"))
        nc.createDimension("epoch", len(epochs))
        pf = vm["prefilter"]
        nc.createVariable(pf["subsat_lat"], "f8", ("epoch",))[:] = epochs["lat"].to_numpy()
        nc.createVariable(pf["subsat_lon"], "f8", ("epoch",))[:] = epochs["lon"].to_numpy()
        nc.createVariable(tvar, "f8", ("epoch",))[:] = _datenum(epochs.index)
        active = np.full((len(pf["active_tracks"]), len(epochs)), -1, dtype="i4")
        position = pd.Series(np.arange(len(epochs)), index=epochs.index)
        used = np.zeros(len(epochs), dtype=int)
        for tid, tr in first.groupby("track_id", sort=True):
            at = position.loc[tr["time"]].to_numpy()
            ok = used[at] < active.shape[0]
            active[used[at[ok]], at[ok]] = tid
            used[at] += 1
        for name, row in zip(pf["active_tracks"], active, strict=True):
            nc.createVariable(name, "i4", ("epoch",))[:] = row
        for tid, tr in pts.groupby("track_id", sort=True):
            chans = sorted(tr["channel"].unique())
            one = tr[tr["channel"] == chans[0]]
            n = len(one)
            tg = nc.createGroup(f"{int(tid):06d}")
            tg.createDimension("ddm", n)
            tg.setncattr("TrackID", int(tid))
            tg.setncattr(vm["track_attrs"]["prn"], int(one["prn"].iloc[0]))
            if "svn" in one:
                tg.setncattr(vm["track_attrs"]["svn"], int(one["svn"].iloc[0]))
            system = str(one["gnss_system"].iloc[0])
            tg.setncattr(vm["track_attrs"]["gnss_system"], _SYSTEM_CODE[system])
            tg.createVariable(tvar, "f8", ("ddm",))[:] = _datenum(one["time"])
            for col, native in vm["track_vars"].items():
                if col in one:
                    values = one[col].to_numpy()
                    tg.createVariable(native, _nc_type(values), ("ddm",), zlib=True)[:] = values
            tg.createVariable("SpecularPathRangeOffset", "f8", ("ddm",))[:] = 0.0
            for ch in chans:
                sub = tr[tr["channel"] == ch]
                if len(sub) != n:
                    raise ValueError(f"track {tid}: front end {ch} has {len(sub)} epochs, the first has {n}")
                cg = tg.createGroup(f"Channel{int(ch)}")
                signal = str(sub["signal"].iloc[0])
                cg.setncattr(vm["channel_attrs"]["signal"],
                             f"{system}_{'E' if system == 'Galileo' else 'L'}{signal[1:]}")
                cg.setncattr(vm["channel_attrs"]["pol"], str(sub["pol"].iloc[0]))
                cg.setncattr(vm["channel_attrs"]["channel_id"], int(sub["channel_id"].iloc[0])
                             if "channel_id" in sub else int(ch) + 1)
                groups: dict[str, object] = {}

                def variable(native, values, cg=cg, groups=groups):
                    folder, _, name = native.rpartition("/")
                    if folder and folder not in groups:
                        groups[folder] = cg.createGroup(folder)
                    target = groups[folder] if folder else cg
                    target.createVariable(name, _nc_type(values), ("ddm",), zlib=True)[:] = values

                for col, native in vm["channel_vars"].items():
                    if col in sub:
                        variable(native, sub[col].to_numpy())
                cg.setncattr("SamplingFrequency", 53.0e6)
                inc = groups.get("Incoherent") or cg.createGroup("Incoherent")
                groups["Incoherent"] = inc
                for k, v in _ddm_attrs(signal).items():
                    inc.setncattr(k, v)
                scaling = (ddm_scaling or {}).get((int(tid), int(ch)))
                if scaling is not None:
                    variable("Incoherent/DDMOutputNumericalScaling", np.asarray(scaling, dtype="float64"))
                q = sub["qflags"].to_numpy(dtype=np.uint64)
                for name, spec in vm["flags"].items():
                    hit = ((q >> np.uint64(BIT[name])) & np.uint64(1)).astype(bool)
                    true = (spec.get("true_values") or [1])[0]
                    variable(spec["var"], np.where(hit, true, 0 if true else 1).astype("u1"))


# ------------------------------------------------------- delay-Doppler maps --
_PEAK_ROW = 25.0                    # delay row of the specular point in the simulated maps
_DDM_SHAPES = {"sea": (8.0, 900.0, 6.0), "land": (1.5, 500.0, 2.0), "inland_water": (0.3, 350.0, 0.0)}


def _ddm_attrs(signal: str) -> dict:
    return {"DelayResolution": DELAY_SPACING_NS["L5" if "5" in signal else "L1"],
            "DopplerResolution": DOPPLER_SPACING_HZ, "IncoherentIntegrations": 1000,
            "NumberOfDelayPixels": N_DELAY, "NumberOfDopplerPixels": N_DOPPLER,
            "TrackingOffsetDelayInPixels": _PEAK_ROW, "TrackingOffsetDopplerHz": 0.0}


def _surface_kind(points: pd.DataFrame) -> np.ndarray:
    water = points["land_type"].to_numpy() == _WATER
    lake = points["coherency"].to_numpy() == 1
    return np.where(lake, "inland_water", np.where(water, "sea", "land"))


def simulate_ddms(points: pd.DataFrame, *, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Invented delay-Doppler maps for the rows of one track and front end of ``simulate_points``.

    One map of 52 delay rows and 20 Doppler columns per row, as stored in a map file (16-bit values),
    and the scaling value of each map that turns it into power counts. The peak sits at the specular
    point and stands over the noise floor by the SNR of the row. Its shape depends on the surface:
    a short peak over inland water, a longer delay tail over land and a wide horseshoe over the sea.
    """
    rng = np.random.default_rng(seed)
    n = len(points)
    rows = np.arange(N_DELAY)[None, :, None] - _PEAK_ROW
    hz = (np.arange(N_DOPPLER) - N_DOPPLER // 2)[None, None, :] * DOPPLER_SPACING_HZ
    kind = _surface_kind(points)
    tail, width, bend = (np.array([_DDM_SHAPES[k][i] for k in kind])[:, None, None] for i in range(3))
    delay = rows - bend * (hz / 1250.0) ** 2
    rise = np.clip(1.0 - np.abs(delay) / 4.3, 0.0, None) ** 2
    shape = np.where(delay < 0, rise, np.maximum(rise, np.exp(-np.clip(delay, 0, None) / tail)))
    shape = shape * np.exp(-(hz / width) ** 2)
    signal = 10.0 ** (points["snr"].to_numpy(dtype="float64") / 10.0)[:, None, None]
    noise = points["noise_mean"].to_numpy(dtype="float64")[:, None, None]
    power = noise * (1.0 + signal * shape) * rng.gamma(1000.0, 1.0 / 1000.0, (n, N_DELAY, N_DOPPLER))
    scaling = power.max(axis=(1, 2)) * 1.02
    stored = np.rint(power / scaling[:, None, None] * DDM_FULL_SCALE).astype("uint16")
    return stored, scaling


def write_ddm_file(path, points: pd.DataFrame, ddm: np.ndarray) -> None:
    """Write the maps of one track and front end as a delay-Doppler map file (``DDMs.nc``).

    ``points`` are the rows of the track and front end, ``ddm`` the maps of ``simulate_ddms`` in the same
    order. ``read_ddms`` reads the file; with the metadata file of ``write_l1_file(..., ddm_scaling=...)``
    it gives the maps in power counts.
    """
    track, channel = int(points["track_id"].iloc[0]), int(points["channel"].iloc[0])
    system, signal = str(points["gnss_system"].iloc[0]), str(points["signal"].iloc[0])
    with netCDF4.Dataset(path, "w") as nc:
        nc.setncattr("Comment", "Synthetic file written by pysgras.testing. Not a measurement.")
        cg = nc.createGroup(f"{track:06d}").createGroup(f"Channel{channel}")
        cg.setncattr("SignalFrequency", f"{system}_{'E' if system == 'Galileo' else 'L'}{signal[1:]}")
        cg.setncattr("SignalPolarisation", str(points["pol"].iloc[0]))
        ig = cg.createGroup("Incoherent")
        for k, v in _ddm_attrs(signal).items():
            ig.setncattr(k, v)
        for name, size in (("time", len(points)), ("delay", N_DELAY), ("doppler", N_DOPPLER)):
            ig.createDimension(name, size)
        ig.createVariable("IntegrationMidPointTime", "f8", ("time",))[:] = _datenum(points["time"])
        ig.createVariable("DDM", "u2", ("time", "delay", "doppler"), zlib=True)[:] = ddm


# ------------------------------------------------------------ soil moisture --
def simulate_ssm(points: pd.DataFrame, *, grid: str = "ease2-25km", seed: int = 0) -> pd.DataFrame:
    """Invented Level 2 soil moisture from a table of ``simulate_points``.

    The land points of the L1 LHCP front end are collected per track and grid cell. Each group gives one
    row with the mean position and time, the mean reflectivity, the number of points and a soil
    moisture (m3/m3) that turns the reflectivity model of ``simulate_points`` around, with the quality
    bits of the product. Groups without a point of good SNR have no soil moisture, as in the product.
    """
    rng = np.random.default_rng(seed)
    g = get_grid(grid)
    lhcp = points[(points["pol"] == "LHCP") & (points["land_type"] != _WATER) & (points["coherency"] == 0)]
    l1 = lhcp[lhcp["signal"] == "L1"].copy()
    if l1.empty:
        return pd.DataFrame()
    keys = ["sat_id", "granule_id", "track_id", "cell"]
    l1["cell"] = g.cell_id(l1["sp_lon"].to_numpy(), l1["sp_lat"].to_numpy())
    l1["good"] = ~any_set(l1["qflags"], ["low_snr"])
    l1["bad"] = any_set(l1["qflags"], ["low_quality"])
    l1["linear"] = np.where(l1["good"], 10.0 ** (l1["reflectivity"].to_numpy(dtype="float64") / 10.0), np.nan)
    l1["seconds"] = l1["time"].dt.as_unit("ns").astype("int64") / 1e9
    grouped = l1.groupby(keys, observed=True, sort=True)
    out = grouped.agg(seconds=("seconds", "mean"), sp_lat=("sp_lat", "mean"), sp_lon=("sp_lon", "mean"),
                      gnss_system=("gnss_system", "first"), mean=("linear", "mean"), std=("linear", "std"),
                      n_sp_lhcp=("good", "sum"), inc=("inc_angle", "mean"), snr=("snr", "mean"),
                      dem_elev=("reflection_height", "mean"), land_cover=("land_type", "first"),
                      bad=("bad", "mean"), coherent=("coherent_fraction", "mean"),
                      offset=("psr_peak_offset", "mean")).reset_index()
    l5 = lhcp[lhcp["signal"] == "L5"]
    if len(l5):
        l5 = l5.assign(cell=g.cell_id(l5["sp_lon"].to_numpy(), l5["sp_lat"].to_numpy()))
        counts = l5.groupby(keys, observed=True).size().rename("n_sp_l5").reset_index()
        out = out.merge(counts, on=keys, how="left")
    else:
        out["n_sp_l5"] = 0
    n = len(out)
    refl = 10.0 * np.log10(out["mean"].to_numpy())
    ssm = ((refl + 0.03 * (out["inc"].to_numpy() - 30.0) - _LAND_DB) / _LAND_DB_PER
           + rng.normal(0, 0.015, n))
    spread = np.nan_to_num(out["std"].to_numpy() / out["mean"].to_numpy())
    table = pd.DataFrame({
        "time": pd.to_datetime(np.rint(out["seconds"].to_numpy() * 1e3) / 1e3, unit="s", utc=True),
        "sat_id": out["sat_id"].astype(str),
        "granule_id": out["granule_id"].astype(str).str.replace("_L1_", "_L2-SSM_"),
        "track_id": out["track_id"].astype("int32"), "sp_lat": out["sp_lat"], "sp_lon": out["sp_lon"],
        "gnss_system": out["gnss_system"].astype(str),
        "ssm": np.where(np.isfinite(refl), np.clip(ssm, 0.0, 0.6), np.nan).astype("float32"),
        "uncertainty_db": (10.0 * np.log10(1.0 + spread)).astype("float32"),
        "refl_lhcp_db": refl.astype("float32"), "refl_rhcp_db": np.full(n, np.nan, dtype="float32"),
        "n_sp_lhcp": out["n_sp_lhcp"].astype("int16"), "n_sp_rhcp": np.zeros(n, dtype="int16"),
        "agb": (5.0 + 150.0 * np.clip(np.nan_to_num(ssm) - 0.10, 0, None)).astype("float32"),
        "dem_elev": out["dem_elev"].astype("float32"),
        "dem_slope": np.abs(rng.normal(0.8, 0.6, n)).astype("float32"),
        "land_cover": out["land_cover"].astype("int16"),
        "n_sp_l5": out["n_sp_l5"].fillna(0).astype("int16"),
        "l1_low_quality": out["bad"].to_numpy() > 0.5,
    })
    bits = {
        "q_std_l1_lhcp": spread > 1.0, "q_snr_l1_lhcp": out["snr"].to_numpy() < 0.5,
        "q_high_elevation": table["dem_elev"].to_numpy() > 2000.0,
        "q_high_slope": table["dem_slope"].to_numpy() > 2.5,
        "q_peak_distance": out["offset"].to_numpy() > 1.8, "q_clip_min": np.nan_to_num(ssm, nan=0.3) <= 0.0,
        "q_clip_max": np.nan_to_num(ssm, nan=0.3) >= 0.6, "alg_single_pol": np.ones(n, dtype=bool),
        "aux_no_dynamic": rng.random(n) < 0.1, "q_high_coherence": out["coherent"].to_numpy() > 0.5,
    }
    names = list(_ssm_bits())
    for name in names:
        table[name] = bits.get(name, np.zeros(n, dtype=bool))
    table["q_any"] = table[[c for c in names if c.startswith("q_") and c != "q_any"]].any(axis=1)
    return table.sort_values(["sat_id", "granule_id", "track_id", "time"]).reset_index(drop=True)


def _ssm_bits() -> dict:
    """Bit numbers of the quality word of the simulated soil-moisture product, by column name."""
    name, _ = select_l2_varmap("SSM", SYNTHETIC_VERSION)
    return dict(load_varmap(name)["bits"]["ssm_quality"])


def write_l2_ssm_file(path, table: pd.DataFrame) -> None:
    """Write the rows of one granule of ``simulate_ssm`` as a Level 2 soil-moisture file (``L2OP-SSM.nc``).

    The reverse of ``read_l2`` for this product: one group per track, soil moisture in percent, the
    quality bits packed into one word, and the attributes that give the satellite and the granule.
    """
    name, _ = select_l2_varmap("SSM", SYNTHETIC_VERSION)
    vm = load_varmap(name)
    bits = vm["bits"]["ssm_quality"]
    gid = str(table["granule_id"].iloc[0])
    sat, stamp, hour = gid[2], gid.split("_")[2], gid[-2:]
    with h5py.File(path, "w") as f:
        f.attrs["L2_ProcessorName"] = "Synthetic soil moisture (pysgras.testing)"
        f.attrs["L2_ProcessorVersion"] = SYNTHETIC_VERSION
        f.attrs["L1Merge_ProcessorVersion"] = SYNTHETIC_VERSION
        f.attrs["Satellite"] = f"HydroGNSS-{sat}"
        f.attrs["DataTag"] = f"{stamp[:4]}-{stamp[4:6]}\\{stamp[6:]}\\H{hour}_synthetic"
        f.attrs["Comment"] = "Synthetic file written by pysgras.testing. Not a measurement."
        for tid, tr in table.groupby("track_id", sort=True):
            grp = f.create_group(f"{int(tid):06d}")
            grp.attrs["Signal"] = str(tr["gnss_system"].iloc[0])
            grp[vm["lat"]] = tr["sp_lat"].to_numpy(dtype="float64")
            grp[vm["lon"]] = tr["sp_lon"].to_numpy(dtype="float64")
            grp[vm["time"]["var"]] = _datenum(tr["time"])
            empty = tr["ssm"].isna().to_numpy()
            word = np.zeros(len(tr), dtype="uint32")
            for col, bit in bits.items():
                word |= tr[col].to_numpy(dtype=bool).astype("uint32") << np.uint32(bit)
            for col, spec in vm["vars"].items():
                if col == "ssm_quality":
                    values = np.where(empty, np.uint32(4294967295), word).astype("uint32")
                elif col == "l1_low_quality":
                    values = np.where(empty, 4294967295, tr[col].to_numpy(dtype=bool)).astype("uint32")
                elif col == "ssm":
                    values = tr[col].to_numpy(dtype="float64") / float(spec.get("scale", 1.0))
                else:
                    values = tr[col].to_numpy()
                grp[spec["var"]] = values
