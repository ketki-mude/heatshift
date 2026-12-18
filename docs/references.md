# Research and references

HeatShift builds upon existing research in energy-efficient AI and sustainable computing. It does not claim a new idea: it combines published ideas into one open, reproducible system.

## GPU Power Management and LLM Serving

- Stojkovic, J., Zhang, C., Goiri, Í., Torrellas, J., Choukse, E. **DynamoLLM: Designing LLM Inference Clusters for Performance and Energy Efficiency.** IEEE HPCA 2025, pp. 1348–1362. [doi:10.1109/HPCA61900.2025.00102](https://doi.org/10.1109/HPCA61900.2025.00102). Reconfigures inference clusters, including GPU frequency, for energy under latency targets.
- Stojkovic, J., Zhang, C., Goiri, Í., Choukse, E., Qiu, H., Fonseca, R., Torrellas, J., Bianchini, R. **TAPAS: Thermal- and Power-Aware Scheduling for LLM Inference in Cloud Platforms.** ASPLOS 2025, pp. 1266–1281. [doi:10.1145/3676641.3716025](https://doi.org/10.1145/3676641.3716025). Uses temperature and power history to place and reconfigure inference work.
- Li, Y., Hu, Z., Choukse, E., Fonseca, R., Suh, G. E., Gupta, U. **EcoServe: Designing Carbon-Aware AI Inference Systems.** Preprint, [arXiv:2502.05043](https://arxiv.org/abs/2502.05043), 2025.
- Lu, Ge, Liang, Zhou, Wang. **ETCInfer: An Energy-efficient Thermal-aware Cooling-joint Scheduler for LLM Inference in AI Datacenters.** Preprint, [arXiv:2609.15230](https://arxiv.org/abs/2609.15230), 2026. Chooses cooling settings and GPU frequency together.
- Lu, Liang, Guan, Wang. **HeatCache: Thermal-aware Energy-efficient LLM Inference Scheduling for Chassis-level Liquid Cooling in Sustainable Edge Server Rooms.** Preprint, [arXiv:2609.12449](https://arxiv.org/abs/2609.12449), 2026.

## Carbon and Water-Aware Computing

- Li, B., Samsi, S., Gadepally, V., Tiwari, D. **Clover: Toward Sustainable AI with Carbon-Aware Machine Learning Inference Service.** SC 2023. [doi:10.1145/3581784.3607034](https://doi.org/10.1145/3581784.3607034).
- Li, P., Yang, J., Islam, M. A., Ren, S. **Making AI Less "Thirsty".** Communications of the ACM 68(7), 54–61, 2025. [doi:10.1145/3724499](https://doi.org/10.1145/3724499).
- Jiang, Y., Basu Roy, R., Kanakagiri, R., Tiwari, D. **WaterWise: Co-optimizing Carbon- and Water-Footprint Toward Environmentally Sustainable Cloud Computing.** PPoPP 2025, pp. 297–311. [doi:10.1145/3710848.3710891](https://doi.org/10.1145/3710848.3710891).

## Cooling-Aware Computing

- Liu, Z., Chen, Y., Bash, C., Wierman, A., Gmach, D., Wang, Z., Marwah, M., Hyser, C. **Renewable and Cooling Aware Workload Management for Sustainable Data Centers.** ACM SIGMETRICS 2012, pp. 175–186. [doi:10.1145/2254756.2254779](https://doi.org/10.1145/2254756.2254779). Schedules deferrable work against prices, renewables and cooling efficiency (outside air vs chiller), the closest earlier idea to HeatShift's timing.
- Xu, H., Feng, C., Li, B. **Temperature Aware Workload Management in Geo-distributed Datacenters.** USENIX ICAC 2013, pp. 303–314 ([paper](https://www.usenix.org/conference/icac13/technical-sessions/presentation/xu_hong)); extended in IEEE TPDS 26(6), 2015, [doi:10.1109/TPDS.2014.2325836](https://doi.org/10.1109/TPDS.2014.2325836).
- Lu, Wang. **A Thermal-Aware Workload Scheduler for High-Performance LLM Inference in Cooling-Regulated Datacenters.** ACM SIGEnergy Energy Informatics Review 5(2), 98–104, 2025. [doi:10.1145/3757892.3757906](https://doi.org/10.1145/3757892.3757906).

## AI Workload Datasets

- Wang, Chen, Li, Kang, Fang, Zhou, et al. **BurstGPT: A Real-World Workload Dataset to Optimize LLM Serving Systems.** KDD 2025, pp. 5831–5841. [doi:10.1145/3711896.3737413](https://doi.org/10.1145/3711896.3737413). The request trace HeatShift replays.
- Patel, P., Choukse, E., Zhang, C., Shah, A., Goiri, Í., Maleki, S., Bianchini, R. **Splitwise: Efficient Generative LLM Inference Using Phase Splitting.** ISCA 2024, pp. 118–132. [doi:10.1109/ISCA59077.2024.00019](https://doi.org/10.1109/ISCA59077.2024.00019). Source of the Azure LLM inference trace used for token sizes.

## Data Center Energy

- Shehabi, A., et al. **2024 United States Data Center Energy Usage Report.** Lawrence Berkeley National Laboratory, LBNL-2001637, 2024. [doi:10.71468/P1WC7Q](https://doi.org/10.71468/P1WC7Q). Source of the idle-to-busy server power ratio.

Every data source, with its licence, is listed in [data/README.md](../data/README.md).
