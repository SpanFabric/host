#pragma once
#include "execution.hpp"

// In-process harness controls. No wire representation. Never select faults via client input.
namespace span::testing {
enum class Fault { None, AfterContext, AfterView, MapBusyOnce, WithholdCompletion };
Status open_probe(Profile profile, const char* uuid, uint32_t epoch, Session& out,
                  Fault fault=Fault::None);
}
