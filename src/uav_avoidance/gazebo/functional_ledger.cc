// Journal rigid-body observations from the physics update in a functional world copy.
#include <algorithm>
#include <array>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <memory>
#include <string>
#include <vector>

#include <gz/math/Pose3.hh>
#include <gz/plugin/Register.hh>
#include <gz/sim/EntityComponentManager.hh>
#include <gz/sim/Model.hh>
#include <gz/sim/Link.hh>
#include <gz/sim/System.hh>
#include <gz/sim/Util.hh>
#include <gz/sim/World.hh>
#include <gz/sim/components/ContactSensorData.hh>

namespace uav_avoidance
{
class FunctionalLedger : public gz::sim::System,
                         public gz::sim::ISystemConfigure,
                         public gz::sim::ISystemPreUpdate,
                         public gz::sim::ISystemPostUpdate,
                         public gz::sim::ISystemReset
{
  public: void Configure(const gz::sim::Entity &_entity,
      const std::shared_ptr<const sdf::Element> &_sdf,
      gz::sim::EntityComponentManager &, gz::sim::EventManager &) override
  {
    this->world = gz::sim::World(_entity);
    this->ledger.open(_sdf->Get<std::string>("path"), std::ios::out | std::ios::trunc);
    this->ledger << std::setprecision(17);
    const auto boundaryPath = _sdf->Get<std::string>("boundary_path", "").first;
    if (!boundaryPath.empty())
    {
      this->boundary.open(boundaryPath, std::ios::out | std::ios::trunc);
      this->boundary << std::setprecision(17);
    }
    this->motion = _sdf->Get<std::string>("motion", "").first;
    if (!this->motion.empty())
    {
      this->origin = _sdf->Get<gz::math::Vector3d>("origin");
      this->velocity = _sdf->Get<gz::math::Vector3d>("velocity");
      this->delay = _sdf->Get<double>("delay");
      this->duration = _sdf->Get<double>("duration");
    }
  }

  public: void Reset(const gz::sim::UpdateInfo &,
      gz::sim::EntityComponentManager &) override
  {
    ++this->epoch;
    this->collisionEntities.clear();
    this->droneEntity = gz::sim::kNullEntity;
    this->movingEntity = gz::sim::kNullEntity;
    this->publishedPause = false;
    this->advanced = false;
  }

  public: void PreUpdate(const gz::sim::UpdateInfo &_info,
      gz::sim::EntityComponentManager &_ecm) override
  {
    this->CacheEntities(_ecm);
    // A reset can restore the entity graph before Contact rediscovers its
    // sensors. Register missing slots before physics runs so every active
    // tick still has a DART contact-data provider.
    for (auto collision : this->collisionEntities)
    {
      if (!_ecm.Component<gz::sim::components::ContactSensorData>(collision))
        _ecm.CreateComponent(collision, gz::sim::components::ContactSensorData());
    }
    if (this->motion.empty() || _info.paused || _info.dt.count() <= 0)
      return;
    const double seconds = std::chrono::duration<double>(_info.simTime).count();
    const auto position = this->origin + this->velocity *
        std::clamp(seconds - this->delay, 0.0, this->duration);
    if (this->movingEntity != gz::sim::kNullEntity)
      gz::sim::Model(this->movingEntity).SetWorldPoseCmd(_ecm,
          gz::math::Pose3d(position, gz::math::Quaterniond::Identity));
  }

  public: void PostUpdate(const gz::sim::UpdateInfo &_info,
      const gz::sim::EntityComponentManager &_ecm) override
  {
    if (this->droneEntity == gz::sim::kNullEntity ||
        (!this->motion.empty() && this->movingEntity == gz::sim::kNullEntity))
      return;
    if (_info.paused)
    {
      // Physics can refresh a model Pose on entry to pause without a new
      // iteration. Keep this pose distinct from the active contact journal.
      if (this->boundary && this->advanced && !this->publishedPause)
      {
        this->WriteFrame(this->boundary, _info, _ecm);
        this->boundary << '\n' << std::flush;
        this->publishedPause = true;
      }
      return;
    }
    if (_info.dt.count() <= 0 || !this->ledger)
      return;
    this->advanced = true;
    this->publishedPause = false;
    this->WriteFrame(this->ledger, _info, _ecm);
    std::array<const gz::sim::components::ContactSensorData *, 5> sources{};
    std::size_t providers = 0;
    if (this->collisionEntities.size() == sources.size())
    {
      for (std::size_t i = 0; i < sources.size(); ++i)
      {
        sources[i] = _ecm.Component<gz::sim::components::ContactSensorData>(
            this->collisionEntities[i]);
        if (sources[i])
          ++providers;
      }
    }
    this->ledger << '\t' << providers;
    for (const auto *data : sources)
    {
      if (!data)
        continue;
      for (const auto &entry : data->Data().contact())
      {
        this->ledger << '\t' << entry.collision1().name()
                     << '\t' << entry.collision2().name();
      }
    }
    this->ledger << '\n' << std::flush;
  }

  private: void CacheEntities(const gz::sim::EntityComponentManager &_ecm)
  {
    if (this->movingEntity == gz::sim::kNullEntity && !this->motion.empty())
      this->movingEntity = this->world.ModelByName(_ecm, this->motion);
    if (this->droneEntity == gz::sim::kNullEntity)
      this->droneEntity = this->world.ModelByName(_ecm, "x3");
    if (this->droneEntity == gz::sim::kNullEntity || !this->collisionEntities.empty())
      return;
    for (auto linkId : gz::sim::Model(this->droneEntity).Links(_ecm))
    {
      for (auto collisionId : gz::sim::Link(linkId).Collisions(_ecm))
        this->collisionEntities.push_back(collisionId);
    }
  }

  private: void WriteFrame(std::ostream &_stream,
      const gz::sim::UpdateInfo &_info, const gz::sim::EntityComponentManager &_ecm)
  {
    const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(_info.simTime).count();
    _stream << this->epoch << '\t' << _info.iterations << '\t' << ns;
    this->WritePose(_stream, gz::sim::worldPose(this->droneEntity, _ecm));
    if (!this->motion.empty())
      this->WritePose(_stream, gz::sim::worldPose(this->movingEntity, _ecm));
    else
      _stream << "\t-";
  }

  private: void WritePose(std::ostream &_stream, const gz::math::Pose3d &_pose)
  {
    _stream << '\t' << _pose.Pos().X() << ',' << _pose.Pos().Y() << ',' << _pose.Pos().Z()
            << ',' << _pose.Rot().X() << ',' << _pose.Rot().Y() << ',' << _pose.Rot().Z()
            << ',' << _pose.Rot().W();
  }

  private: gz::sim::World world{gz::sim::kNullEntity};
  private: gz::sim::Entity droneEntity{gz::sim::kNullEntity};
  private: gz::sim::Entity movingEntity{gz::sim::kNullEntity};
  private: std::ofstream ledger, boundary;
  private: bool publishedPause{false}, advanced{false};
  private: std::string motion;
  private: gz::math::Vector3d origin;
  private: gz::math::Vector3d velocity;
  private: double delay{0};
  private: double duration{0};
  private: unsigned long epoch{0};
  private: std::vector<gz::sim::Entity> collisionEntities;
};
}

GZ_ADD_PLUGIN(uav_avoidance::FunctionalLedger, gz::sim::System,
    gz::sim::ISystemConfigure, gz::sim::ISystemPreUpdate,
    gz::sim::ISystemPostUpdate, gz::sim::ISystemReset)
